"""コードの形のラチェット（悪化した向きだけ落とす。標準ライブラリのみ）。
台帳は docs/metrics/code-shape.json。

- 予算内は自由に増やせる
- **すでに予算を超えているものは、1 も増やせない**
- **新しく予算を超えるものを作らない**
- 予算を超えている箇所の総数を増やさない
- 読めなかった（測れていない）ファイルを増やさない（測れないものは、どれだけ膨らんでも鳴らないため）

予算内の行を台帳に反映するなら `python3 scripts/code_shape --update-baseline <直したファイル…>` で、
その行だけ台帳を書き直す。
**台帳を書き直しても、予算超えの値は上げられない**:
台帳を枝の分かれ目（origin/main との merge-base）の台帳と比べ、予算超えの値の上昇と
新しい予算超え（改名で鍵が変わったものを含む）、main に無い読めないファイルを落とす。
台帳の置き場を移しても、分かれ目の元の台帳と比べる。直し方は分割か削減。
**予算の定数 BUDGET も上げられない**:
分かれ目の門（このファイル。置き場を移しても同じ名前の元の門）の BUDGET より大きい値を落とす。
下げる・同じは通る。分かれ目に門か BUDGET という名前が無ければ比べない。
BUDGET は直下のリテラルの代入で書き、後から書き換えない（比べる側は実行せずに読むため）。
main への push では分かれ目が自分自身になるので、この比較が効くのは PR の段。
CI は checkout の fetch-depth: 0 が要る。
ディレクトリの指標（dirs・prefixes）は、名指ししたファイルの親ディレクトリの行も書き直す
（束ねたら動かしたファイルを名指し）。
雛形の更新で指標が増えたら `--add-missing-kinds`（無い指標の行だけ足す）。
減らしたら同じコマンドで台帳を下げる（下げないと、次に増やしても気づけない余白が残る）。
引数なしの全体の書き直しは
台帳の作成・作り直しだけに使う（別の変更が積んだ増加まで黙って入るため）。
絶対値の合否にしないのは、普通の作業で鳴り続ける門は無視されるから。

コピー後に直すのは BUDGET（健全の目安）と MIN_FILES / MIN_FUNCTIONS（走査が空振りしていない目安）。
測り方は scripts/code_shape/（同じく init の雛形）。

実行: python3 tests/test_code_shape_ratchet.py   -> 末尾に ALL_PASS（pytest からも収集される）
"""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))  # scripts/code_shape/（パッケージ）を import する
import code_shape as shape_mod  # noqa: E402

#: 健全の目安（code-complexity-audit スキルの目安）。
#: 導入したら `python3 scripts/code_shape` の分布を見て、
#: 90 パーセンタイルより少し上に置く。下げすぎると普通の作業で鳴り、無視される。
#: dirs（ディレクトリ直下の実装ファイル）は 15 本、
#: prefixes（名前の頭が同じ兄弟ファイル）は 2 本まで。
#: 3 本並んだら、名前でディレクトリを代用している（`receipt-*.ts` → `receipt/`）。
BUDGET = {"files": 300, "functions": 60, "complexity": 15, "per_file": 25, "dirs": 15,
          "prefixes": 2}
LABEL = {"files": "ファイルの実行行", "functions": "関数の中身の行数", "complexity": "関数の複雑度",
         "per_file": "ファイルあたりの関数の本数", "dirs": "ディレクトリ直下の実装ファイルの本数",
         "prefixes": "名前の頭が同じ兄弟ファイルの本数（ディレクトリに束ねる合図）"}
#: 走査の母集団の下限（導入時の件数の 8 割ほど）。これを割ったら、測る場所の指定が壊れている。
MIN_FILES = 23  # 実測 29 本の 8 割
MIN_FUNCTIONS = 170  # 実測 212 本の 8 割


#: 比べる相手の枝（PR の base の次に、上から順に引けるものを使う）。
#: origin/HEAD は古い枝を指したまま残ることがあるので最後。
MAIN_REFS = ("origin/main", "origin/master", "origin/HEAD")


def grew_while_over_budget(kind: str, now: dict, base: dict) -> list[str]:
    """すでに予算を超えているのに増えたもの（判定の正本。陽性対照もこれを呼ぶ）。"""
    budget = BUDGET[kind]
    return [f"{name}: {base[kind][name]} → {v}（予算 {budget}）" for name, v in now[kind].items()
            if name in base[kind] and base[kind][name] > budget and v > base[kind][name]]


def born_over_budget(kind: str, now: dict, base: dict) -> list[str]:
    """新しく予算を超えたもの（判定の正本）。"""
    budget = BUDGET[kind]
    return [f"{name}: {v}（予算 {budget}）" for name, v in now[kind].items()
            if v > budget and base[kind].get(name, 0) <= budget]


def over_count(d: dict) -> int:
    return sum(1 for kind, budget in BUDGET.items() for v in d.get(kind, {}).values() if v > budget)


def checks(now: dict, base: dict | None) -> list[tuple[str, bool]]:
    if base is None:
        return [(f"台帳がある（無い: {shape_mod.BASELINE}。"
                 "`python3 scripts/code_shape --update-baseline` で作る）",
                 False)]
    missing = [k for k in shape_mod.KINDS if k not in base]
    if missing:  # 雛形の更新で増えた指標。空として比べると、
        # いまある借金が全部「新しく超えた」に見える
        return [(f"台帳に指標がある（無い: {missing}。"
                 "`python3 scripts/code_shape --add-missing-kinds` で足す）", False)]
    unreadable = sorted(set(now.get("unreadable", {})) - set(base.get("unreadable", {})))
    base = {k: base.get(k, {}) for k in shape_mod.KINDS}
    impl = len(now["per_file"])  # 実装のファイル（files にはテストも入るので水増しを避ける）
    # 関数もテストの補助関数が入るので、実装のファイルの関数だけ数える
    funcs = sum(1 for k in now["functions"] if k.split("::", 1)[0] in now["per_file"])
    out = [(f"走査が空振りしていない（実装のファイル {impl}・関数 {funcs}）",
            impl >= MIN_FILES and funcs >= MIN_FUNCTIONS)]
    # 置き場が無いと、そこのテストを黙って測らない（空振りの下限は実装のファイルしか数えない）
    absent = [d for d in shape_mod.TEST_TARGETS if not (shape_mod.ROOT / d).is_dir()]
    out.append((f"テストの置き場が全部ある（無い: {absent or 'なし'}）", not absent))
    for kind in shape_mod.KINDS:
        worse, born = grew_while_over_budget(kind, now, base), born_over_budget(kind, now, base)
        out.append((f"{LABEL[kind]}: 予算超えのものが増えていない（{worse or 'なし'}）", not worse))
        out.append((f"{LABEL[kind]}: 新しく予算を超えたものが無い（{born or 'なし'}）", not born))
    before, after = over_count(base), over_count(now)
    out.append((f"予算超えの総数が増えていない（{before} → {after}）", after <= before))
    out.append((f"読めなかったファイルが増えていない（{unreadable or 'なし'}）", not unreadable))
    return out


def _git(root: Path, *args: str) -> tuple[int, str]:
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE")}
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                       encoding="utf-8", env=env)
    return r.returncode, r.stdout


def _at_base(root: Path, base: str, rel: str) -> tuple[list[str], list[str]]:
    """(分かれ目にあるファイル, 分かれ目での rel の指定の候補)。候補は git show に渡す形。

    同じ置き場に無ければ、同じ名前でこの枝が消したファイル（移設元）を候補にする
    （リポ全体で探すのは、ディレクトリごとの改名も拾うため。
    残っている同名のファイルは別のプロジェクトのもの）。
    """
    code, listed = _git(root, "ls-tree", "-r", "-z", "--name-only", base, "--", ".")
    if code != 0:
        raise ValueError(f"{base[:7]} の中身を読めない")
    names = listed.split("\0")
    if rel in names:
        return names, [f"./{rel}"]
    code, deleted = _git(root, "diff", "--no-renames", "--no-relative", "--diff-filter=D",
                         "--name-only", "-z", base)
    if code != 0:
        raise ValueError(f"{base[:7]} との差分を読めない")
    return names, [n for n in deleted.split("\0") if n and Path(n).name == Path(rel).name]


def _show(root: Path, base: str, found: str) -> str:
    code, text = _git(root, "show", f"{base}:{found}")
    if code != 0:
        raise ValueError(f"{base[:7]}:{found} を読めない")
    return text


def _ledger_at(root: Path, base: str, rel: str) -> str | None:
    """分かれ目での台帳の指定。台帳が無かったときは None。

    新しい置き場に無いだけで「比べる相手が無い」にすると、移すだけで比較を外せる。
    """
    names, found = _at_base(root, base, rel)
    if len(found) == 1:
        return found[0]
    if found or any(n.startswith("scripts/code_shape/") for n in names):
        raise ValueError(f"main に測る道具か台帳があるのに、{rel} の元の台帳を決められない"
                         f"（候補: {found or 'なし'}）")
    return None


def _heads(root: Path) -> tuple[str, ...]:
    """分かれ目を取る側の先端。merge の途中は取り込む側も含める。"""
    merging, _ = _git(root, "rev-parse", "-q", "--verify", "MERGE_HEAD")
    return ("HEAD", "MERGE_HEAD") if merging == 0 else ("HEAD",)


def fork_point(root: Path) -> tuple[str | None, str]:
    """枝の分かれ目（HEAD と main の merge-base）を返す。

    比べる相手が無いときは (None, 理由)。相手があるはずなのに読めないときは ValueError。
    main の先端でなく分かれ目を読むのは、main が後で値を下げただけの枝を落とさないため。
    merge の途中（commit 前）は取り込む側も含めて分かれ目を取る（commit 後と同じ結果にする）。
    対象外: squash（commit 後も同じ）・cherry-pick の途中、3 本以上を同時に取り込む merge、
    pre-merge-commit hook からの呼び出し。
    3 本以上の merge は、途中で通っても commit 後に落ちることもある。
    """
    code, remotes = _git(root, "remote")
    if code != 0:
        if any((d / ".git").exists() for d in (root, *root.parents)):
            raise ValueError("git を読めない")
        return None, "git の外"
    if "origin" not in remotes.split():
        return None, "origin が無い"
    heads = _heads(root)
    pr_base = os.environ.get("GITHUB_BASE_REF")  # CI の checkout は origin/HEAD を作らない
    for ref in ((f"origin/{pr_base}",) if pr_base else ()) + MAIN_REFS:
        code, out = _git(root, "merge-base", ref, *heads)
        if code == 0:
            break
    else:
        raise ValueError(f"{MAIN_REFS} との分かれ目を引けない。"
                         "CI は checkout の fetch-depth: 0 が要る")
    return out.strip(), ""


def main_ledger(root: Path, rel: str) -> tuple[dict | None, str]:
    """分かれ目の台帳を返す。比べる相手が無いときは (None, 理由)、読めないときは ValueError。"""
    base, why = fork_point(root)
    if base is None:
        return None, why
    found = _ledger_at(root, base, rel)
    if found is None:
        return None, "main にまだ台帳が無い"
    return json.loads(_show(root, base, found)), ""


def _names_budget(tree: ast.AST) -> bool:
    """どこかに BUDGET という名前（変数・import した名前）があるか。文字列の中は数えない。"""
    return any("BUDGET" in (getattr(n, "id", None),
                            getattr(n, "asname", None) or getattr(n, "name", None))
               for n in ast.walk(tree))


def _budget_in(source: str, owner: str) -> dict:
    """門のソースの直下で BUDGET に代入しているリテラル（実行せず構文木で読む）。

    BUDGET という名前が無ければ空。名前があるのに直下のリテラル代入が取れなければ ValueError
    （import・if の中・タプル代入を「予算が無い」と扱うと、次の PR で黙って上げられる）。
    """
    try:
        tree = ast.parse(source)
        values = [node.value for node in tree.body
                  if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None
                  and any(getattr(t, "id", "") == "BUDGET"
                          for t in getattr(node, "targets", None) or [node.target])]
        if values:
            return dict(ast.literal_eval(values[-1]))
    except (SyntaxError, ValueError, TypeError) as e:
        raise ValueError(f"{owner}の BUDGET を値として読めない: {e}") from e
    if _names_budget(tree):
        raise ValueError(f"{owner}の BUDGET を値として読めない: 直下のリテラル代入でない")
    return {}


def budget_checks(root: Path, gate: Path, budget: dict) -> list[tuple[str, bool]]:
    """予算の定数を比べる（定数を上げれば台帳の比較が通るので、ここで落とす）。

    root はリポジトリの直下、gate は BUDGET を書いたファイル、budget は効いている値。
    gate の書き方も見るのは、読めない形を main に入れると、以後の比較ができなくなるため。
    """
    try:
        written = _budget_in(gate.read_text(encoding="utf-8"), "この門") == budget
        out = [("予算の定数 BUDGET が直下のリテラルのまま効いている", written)]
        base, _ = fork_point(root)
        if base is None:
            return out
        rel = gate.resolve().relative_to(root).as_posix()
        _, found = _at_base(root, base, rel)
        if len(found) > 1:
            raise ValueError(f"{rel} の元の門を決められない（候補: {found}）")
        main = _budget_in(_show(root, base, found[0]), "main の門") if found else {}
    except ValueError as e:
        return [(f"予算の定数 BUDGET を確かめられる（{e}）", False)]
    raised = [f"{kind}: {main[kind]} → {v}" for kind, v in budget.items()
              if kind in main and v > main[kind]]
    return [*out, (f"予算の定数 BUDGET が main より上がっていない（{raised or 'なし'}）",
                   not raised)]


def main_checks(ledger: dict | None, root: Path, rel: str) -> list[tuple[str, bool]]:
    """台帳そのものを main の台帳と比べる。

    台帳を書き直せば今の測定との比較は通るので、予算超えの値の上昇と新しい予算超えはここで落とす。
    """
    if ledger is None:  # 台帳が無いことは checks が落とす
        return []
    try:
        main, why = main_ledger(root, rel)
    except ValueError as e:
        return [(f"main の台帳を読める（{e}）", False)]
    if main is None:
        return [(f"main の台帳と比べる相手が無い（{why}）", True)]
    out = []
    for kind in shape_mod.KINDS:
        if kind not in main:  # 雛形の更新で足した指標は、main にはまだ無い
            continue
        here = {kind: ledger.get(kind, {})}
        raised = grew_while_over_budget(kind, here, main)
        born = born_over_budget(kind, here, main)
        out.append((f"{LABEL[kind]}: 予算超えの値が main の台帳より上がっていない"
                    f"（{raised or 'なし'}）", not raised))
        out.append((f"{LABEL[kind]}: 台帳に main に無い予算超えを足していない（{born or 'なし'}）",
                    not born))
    added = sorted(set(ledger.get("unreadable", {})) - set(main.get("unreadable", {})))
    out.append((f"台帳に main に無い読めないファイルを足していない（{added or 'なし'}）",
                not added))
    return out


def _load() -> tuple[dict, dict | None]:
    base_path = shape_mod.BASELINE
    base = json.loads(base_path.read_text(encoding="utf-8")) if base_path.exists() else None
    return shape_mod.measure(), base


def all_checks() -> list[tuple[str, bool]]:
    now, base = _load()
    rel = shape_mod.BASELINE.relative_to(shape_mod.ROOT).as_posix()
    return (checks(now, base) + main_checks(base, shape_mod.ROOT, rel)
            + budget_checks(shape_mod.ROOT, Path(__file__), BUDGET))


def failures() -> list[str]:
    return [label for label, ok in all_checks() if not ok]


def test_the_ratchet_bites() -> None:
    """陽性対照: 判定の正本そのものが、増加・新規の超過を挙げ、
    予算内の増減と借金の返済は挙げない。"""
    for kind in shape_mod.KINDS:
        b = BUDGET[kind]
        base = {k: {} for k in shape_mod.KINDS}
        base[kind] = {"over": b + 5, "inside": b - 1}
        now = {k: {} for k in shape_mod.KINDS}
        now[kind] = {"over": b + 6, "inside": b + 1, "new": b + 1}
        assert [h.split(":")[0] for h in grew_while_over_budget(kind, now, base)] == ["over"]
        assert sorted(
            h.split(":")[0] for h in born_over_budget(kind, now, base)
        ) == ["inside", "new"]
        ok = {k: {} for k in shape_mod.KINDS}
        ok[kind] = {"over": b + 4, "inside": b}
        assert not grew_while_over_budget(kind, ok, base) and not born_over_budget(kind, ok, base)


def test_code_shape_ratchet() -> None:
    """pytest から収集されたときも同じ検査を行う（import 時には測らない）。"""
    assert not failures(), "\n".join(failures())


if __name__ == "__main__":
    ok = True
    for label, res in all_checks():
        print(("PASS " if res else "FAIL ") + label)
        ok = ok and res
    print()
    print("ALL_PASS" if ok else "HAS_FAILURE")
    raise SystemExit(0 if ok else 1)
