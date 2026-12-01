"""台帳を書き直しても、予算超えの値は main の台帳より上げられないことの検査。

台帳だけを書き直せば今の測定との比較は通るので、枝の分かれ目（merge-base）の台帳と比べる。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_code_shape_ratchet as ratchet

REL = "docs/metrics/code-shape.json"
OVER = ratchet.BUDGET["files"] + 10
ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


@pytest.fixture(autouse=True)
def _no_outer_git(monkeypatch) -> None:
    monkeypatch.delenv("GITHUB_BASE_REF", raising=False)  # CI の PR でだけ入る
    # pre-commit が渡す GIT_INDEX_FILE などが残ると、使い捨てリポの比較が本体の index を読む
    for key in [k for k in os.environ if k.startswith("GIT_")]:
        monkeypatch.delenv(key)


def _ledger(**files: int) -> dict:
    return {kind: {} for kind in ratchet.shape_mod.KINDS} | {"files": files}


def _git(repo: Path, *args: str) -> None:
    config = ["-c", "user.name=t", "-c", "user.email=t@example.com",
              "-c", "core.hooksPath=/dev/null"]
    subprocess.run(["git", "-C", str(repo), *config, *args], check=True, capture_output=True,
                   env=ENV)


def _commit(repo: Path, ledger: dict | None, name: str = "c") -> None:
    path = repo / REL
    path.parent.mkdir(parents=True, exist_ok=True)
    if ledger is not None:
        path.write_text(json.dumps(ledger), encoding="utf-8")
    (path.parent / name).write_text(name, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", name)


def _repo(tmp: Path, main: dict | None, *, origin: bool = True, main_ref: bool = True) -> Path:
    tmp.mkdir(parents=True, exist_ok=True)
    _git(tmp, "init", "-b", "work")
    _commit(tmp, main, "main")
    if origin:
        _git(tmp, "remote", "add", "origin", "/nonexistent")
    if origin and main_ref:
        _git(tmp, "update-ref", "refs/remotes/origin/main", "HEAD")
    return tmp


def _failed(ledger: dict, root: Path) -> list[str]:
    return [label for label, ok in ratchet.main_checks(ledger, root, REL) if not ok]


def test_raising_an_over_budget_row_fails(tmp_path: Path) -> None:
    repo = _repo(tmp_path, _ledger(a=OVER))
    _commit(repo, _ledger(a=OVER + 1))
    failed = _failed(_ledger(a=OVER + 1), repo)
    assert len(failed) == 1 and f"a: {OVER} → {OVER + 1}" in failed[0], failed


def test_adding_an_over_budget_row_fails(tmp_path: Path) -> None:
    """新しい超過も、予算内だった行が超えるのも、改名（別の鍵）も落とす。"""
    repo = _repo(tmp_path, _ledger(a=OVER, inside=1))
    for here in (_ledger(a=OVER, b=OVER), _ledger(a=OVER, inside=OVER), _ledger(renamed=OVER)):
        assert len(_failed(here, repo)) == 1, here


def test_shrinking_and_growth_inside_budget_pass(tmp_path: Path) -> None:
    repo = _repo(tmp_path, _ledger(a=OVER, inside=1))
    for here in (_ledger(a=OVER, inside=1), _ledger(a=OVER - 1),
                 _ledger(a=OVER, inside=ratchet.BUDGET["files"], new=1)):
        assert not _failed(here, repo), here


def test_main_lowered_after_branching_is_not_a_raise(tmp_path: Path) -> None:
    """main が後で値を下げても、触っていない枝は落とさない（比べるのは分かれ目の台帳）。"""
    repo = _repo(tmp_path, _ledger(a=OVER))
    _git(repo, "checkout", "-b", "other")
    _commit(repo, _ledger(a=OVER - 5), "lowered")
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(repo, "checkout", "work")
    assert not _failed(_ledger(a=OVER), repo)


def test_unreadable_main_ledger_fails(tmp_path: Path) -> None:
    """origin があるのに main を引けない（浅い取得など）ときは、黙って通さない。"""
    repo = _repo(tmp_path, _ledger(a=OVER), main_ref=False)
    failed = _failed(_ledger(a=OVER), repo)
    assert len(failed) == 1 and "fetch-depth" in failed[0], failed


def test_nothing_to_compare_passes(tmp_path: Path) -> None:
    """git の外・origin の無いリポ・main にまだ台帳が無いときは、比べる相手が無い。"""
    plain = tmp_path / "plain"
    plain.mkdir()
    local = _repo(tmp_path / "local", _ledger(a=OVER), origin=False)
    first = _repo(tmp_path / "first", None)
    for root in (plain, local, first):
        result = ratchet.main_checks(_ledger(a=OVER * 2), root, REL)
        assert [ok for _, ok in result] == [True], (root.name, result)


def test_kind_missing_in_main_is_not_compared(tmp_path: Path) -> None:
    main = _ledger(a=OVER)
    del main["dirs"]
    repo = _repo(tmp_path, main)
    assert not _failed(_ledger(a=OVER) | {"dirs": {"d": 999}}, repo)


def test_repository_subdirectory(tmp_path: Path) -> None:
    """道具がリポの下の階層にあっても、その階層の台帳を読む。"""
    _git(tmp_path, "init", "-b", "work")
    _commit(tmp_path / "backend", _ledger(a=OVER), "main")
    _git(tmp_path, "remote", "add", "origin", "/nonexistent")
    _git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    failed = _failed(_ledger(a=OVER + 1), tmp_path / "backend")
    assert len(failed) == 1 and f"a: {OVER} → {OVER + 1}" in failed[0], failed


@pytest.mark.parametrize("moved", ["metrics/code-shape.json", "metrics/shape.json"])
def test_moving_the_ledger_does_not_skip_the_comparison(tmp_path: Path, moved: str) -> None:
    """置き場や名前を変えても、main の台帳と比べないまま通ることはない。"""
    repo = _repo(tmp_path, _ledger(a=OVER))
    tool = repo / "scripts" / "code_shape"
    tool.mkdir(parents=True)
    (tool / "constants.py").write_text("", encoding="utf-8")
    _commit(repo, None, "tool")
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    result = ratchet.main_checks(_ledger(a=OVER + 1), repo, moved)
    failed = [label for label, ok in result if not ok]
    assert len(failed) == 1, failed


def test_adding_an_unreadable_row_fails(tmp_path: Path) -> None:
    """読めない扱いにして台帳へ載せると監視から外れるので、main に無い行は落とす。"""
    repo = _repo(tmp_path, _ledger(a=OVER) | {"unreadable": {"old": 1}})
    assert not _failed(_ledger(a=OVER) | {"unreadable": {"old": 1}}, repo)
    failed = _failed(_ledger() | {"unreadable": {"old": 1, "a": 1}}, repo)
    assert len(failed) == 1 and "['a']" in failed[0], failed


def test_default_branch_other_than_main(tmp_path: Path) -> None:
    repo = _repo(tmp_path, _ledger(a=OVER), main_ref=False)
    _git(repo, "update-ref", "refs/remotes/origin/develop", "HEAD")
    _git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/develop")
    failed = _failed(_ledger(a=OVER + 1), repo)
    assert len(failed) == 1 and f"a: {OVER} → {OVER + 1}" in failed[0], failed


def test_renaming_the_project_directory_still_compares(tmp_path: Path) -> None:
    """モノレポのディレクトリごと改名しても、元の台帳と比べる。"""
    _git(tmp_path, "init", "-b", "work")
    _commit(tmp_path / "backend", _ledger(a=OVER), "main")
    _git(tmp_path, "remote", "add", "origin", "/nonexistent")
    _git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(tmp_path, "mv", "backend", "server")
    _git(tmp_path, "commit", "-m", "rename")
    failed = _failed(_ledger(a=OVER + 1), tmp_path / "server")
    assert len(failed) == 1 and f"a: {OVER} → {OVER + 1}" in failed[0], failed


def test_another_projects_ledger_is_not_the_old_one(tmp_path: Path) -> None:
    """残っている同名の台帳（別のプロジェクトのもの）は、移設元にしない。"""
    _git(tmp_path, "init", "-b", "work")
    _commit(tmp_path / "sub", _ledger(a=1), "main")
    _git(tmp_path, "remote", "add", "origin", "/nonexistent")
    _git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert not _failed(_ledger(a=OVER), tmp_path)


def test_pr_base_branch_is_used_first(tmp_path: Path, monkeypatch) -> None:
    """CI の checkout は origin/HEAD を作らないので、PR の base を最初に引く。"""
    repo = _repo(tmp_path, _ledger(a=OVER), main_ref=False)
    _git(repo, "update-ref", "refs/remotes/origin/develop", "HEAD")
    monkeypatch.setenv("GITHUB_BASE_REF", "develop")
    failed = _failed(_ledger(a=OVER + 1), repo)
    assert len(failed) == 1 and f"a: {OVER} → {OVER + 1}" in failed[0], failed


def _merge_without_commit(tmp: Path, *, as_main: bool) -> Path:
    """別の枝で値を上げ、その枝を取り込む merge を commit 前で止める。"""
    repo = _repo(tmp, _ledger(a=OVER))
    _git(repo, "checkout", "-b", "other")
    _commit(repo, _ledger(a=OVER + 5), "raised")
    if as_main:
        _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(repo, "checkout", "work")
    _commit(repo, None, "mine")
    _git(repo, "merge", "--no-commit", "--no-ff", "other")
    return repo


def test_merging_main_midway(tmp_path: Path) -> None:
    """main を取り込む途中は、main で上がった値を落とさず、その上の増加は落とす。"""
    repo = _merge_without_commit(tmp_path, as_main=True)
    assert not _failed(_ledger(a=OVER + 5), repo)
    failed = _failed(_ledger(a=OVER + 6), repo)
    assert len(failed) == 1 and f"a: {OVER + 5} → {OVER + 6}" in failed[0], failed


def test_merging_another_branch_midway(tmp_path: Path) -> None:
    """main でない枝を取り込んでも、その枝が上げた値は通さない。"""
    repo = _merge_without_commit(tmp_path, as_main=False)
    failed = _failed(_ledger(a=OVER + 5), repo)
    assert len(failed) == 1 and f"a: {OVER} → {OVER + 5}" in failed[0], failed


def test_merging_another_branch_after_main_midway(tmp_path: Path) -> None:
    """main の上昇を取り込み済みの枝は、main でない枝を取り込む途中でも通る。"""
    repo = _repo(tmp_path, _ledger(a=OVER))
    _git(repo, "branch", "side")
    _commit(repo, _ledger(a=OVER + 5), "raised")
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(repo, "checkout", "side")
    _commit(repo, None, "side-note")
    _git(repo, "checkout", "work")
    _git(repo, "merge", "--no-commit", "--no-ff", "side")
    assert not _failed(_ledger(a=OVER + 5), repo)


def test_the_gate_calls_the_main_comparison(monkeypatch) -> None:
    """門の入口（failures）が、main との比較を実際の台帳の置き場で呼んでいる。"""
    now = _ledger(a=OVER + 1) | {"unreadable": {}}
    asked = []

    def fake_main_ledger(root: Path, rel: str) -> tuple[dict, str]:
        asked.append((root, rel))
        return _ledger(a=OVER), ""

    monkeypatch.setattr(ratchet, "_load", lambda: (now, now))
    monkeypatch.setattr(ratchet, "main_ledger", fake_main_ledger)
    assert any(f"a: {OVER} → {OVER + 1}" in label for label in ratchet.failures())
    assert asked == [(ratchet.shape_mod.ROOT, REL)]
