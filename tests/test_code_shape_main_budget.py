"""予算の定数 BUDGET は、分かれ目の門より上げられないことの検査。

定数を上げれば台帳の比較が通るので、分かれ目の門の BUDGET と比べる。
使い捨てリポの作り方は test_code_shape_main_ledger.py のものを使う。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_code_shape_ratchet as ratchet
from test_code_shape_main_ledger import _git, _no_outer_git, _repo  # noqa: F401

GATE = "tests/gate.py"
LITERAL = 'BUDGET = {"files": 300}\n'
#: 直下のリテラルとして値を取れない BUDGET の形
UNREADABLE = ("BUDGET = dict(files=300)\n", "from conf import BUDGET\n",
              "if True:\n    BUDGET = {'files': 300}\n", "BUDGET, OTHER = {'files': 300}, 1\n")


def _write(repo: Path, source: str, rel: str = GATE) -> None:
    (repo / rel).parent.mkdir(parents=True, exist_ok=True)
    (repo / rel).write_text(source, encoding="utf-8")


def _fork(tmp: Path, source: str | None) -> Path:
    """main の門が source（None なら門が無い）の使い捨てリポ。"""
    repo = _repo(tmp, None)
    if source is not None:
        _write(repo, source)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-m", "gate")
        _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    return repo


def _failed(repo: Path, files: int, rel: str = GATE) -> list[str]:
    result = ratchet.budget_checks(repo, repo / rel, {"files": files})
    return [label for label, ok in result if not ok]


def test_raising_the_budget_fails(tmp_path: Path) -> None:
    repo = _fork(tmp_path, LITERAL)
    _write(repo, 'BUDGET = {"files": 500}\n')
    failed = _failed(repo, 500)
    assert len(failed) == 1 and "files: 300 → 500" in failed[0], failed


@pytest.mark.parametrize("files", [300, 200])
def test_same_or_lowered_budget_passes(tmp_path: Path, files: int) -> None:
    repo = _fork(tmp_path, LITERAL)
    _write(repo, f'BUDGET = {{"files": {files}}}\n')
    assert not _failed(repo, files)


@pytest.mark.parametrize("form", UNREADABLE)
def test_unreadable_main_budget_fails(tmp_path: Path, form: str) -> None:
    repo = _fork(tmp_path, form)
    _write(repo, LITERAL)
    failed = _failed(repo, 300)
    assert len(failed) == 1 and "main の門の BUDGET を値として読めない" in failed[0], failed


@pytest.mark.parametrize("form", UNREADABLE)
def test_unreadable_branch_budget_fails(tmp_path: Path, form: str) -> None:
    repo = _fork(tmp_path, LITERAL)
    _write(repo, form)
    failed = _failed(repo, 300)
    assert len(failed) == 1 and "この門の BUDGET を値として読めない" in failed[0], failed


def test_value_changed_after_the_literal_fails(tmp_path: Path) -> None:
    repo = _fork(tmp_path, LITERAL)
    _write(repo, LITERAL + 'BUDGET["files"] = 200\n')
    failed = _failed(repo, 200)
    assert len(failed) == 1 and "直下のリテラルのまま" in failed[0], failed


def test_gate_missing_in_main_is_not_compared(tmp_path: Path) -> None:
    repo = _fork(tmp_path, None)
    _write(repo, 'BUDGET = {"files": 500}\n')
    assert not _failed(repo, 500)


def test_moved_gate_is_compared_with_the_old_one(tmp_path: Path) -> None:
    repo = _fork(tmp_path, LITERAL)
    (repo / GATE).unlink()
    _write(repo, 'BUDGET = {"files": 500}\n', "tests/unit/gate.py")
    _git(repo, "add", "-A")
    failed = _failed(repo, 500, "tests/unit/gate.py")
    assert len(failed) == 1 and "files: 300 → 500" in failed[0], failed


def test_the_gate_calls_the_budget_comparison(monkeypatch) -> None:
    """門の入口（failures）が、自分のファイルと効いている BUDGET を渡して比べている。"""
    now = {kind: {} for kind in ratchet.shape_mod.KINDS} | {"unreadable": {}}
    asked = []

    def fake(root: Path, gate: Path, budget: dict) -> list[tuple[str, bool]]:
        asked.append((root, gate.resolve(), budget))
        return [("raised", False)]

    monkeypatch.setattr(ratchet, "_load", lambda: (now, now))
    monkeypatch.setattr(ratchet, "main_ledger", lambda root, rel: (None, "none"))
    monkeypatch.setattr(ratchet, "budget_checks", fake)
    assert "raised" in ratchet.failures()
    assert asked == [(ratchet.shape_mod.ROOT, Path(ratchet.__file__).resolve(), ratchet.BUDGET)]
