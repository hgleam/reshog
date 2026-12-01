# テスト・CI

## テスト構成

`tests/` 配下、pytest。`collect`（外部コマンド I/O）をモックするため macOS 非依存で CI（Linux）でも動く。

件数は pytest 収集数（parametrize 展開後）。合計 475。文書整合のスクリプト型テスト
（`python3 tests/test_doc_*.py` でも走るもの）は pytest からは 1 件に見えるので 1 と数え、
中の検査項目は「対象」に書く。この表と合計は `test_doc_test_counts.py` が実際の収集数と照合する。

| ファイル | 件数 | 対象 |
|---------|------|------|
| `test_models.py` | 6 | `Process.hidden_gpu` の判定（境界値・GPU 常駐/非常駐） |
| `test_parse.py` | 23 | `parse_mem_to_mb` / `parse_top_processes` / `parse_phys_mem` / `parse_free_percentage` / `parse_ps_snapshot` |
| `test_report.py` | 17 | `build_processes` / `build_groups` / `build_app_processes` / 走査幅 / `build_system_memory` / RSS は表示するものだけに取る（collect をモック） |
| `test_group.py` | 19 | `app_label`（`-c` / `-e` の次のコードをスクリプト名にしない）/ `group_label`（親子・器の素通り・循環）/ `group_processes`（合算・順位） |
| `test_render.py` | 16 | `format_mb`（MB→G/M 整形）/ 他プロセス由来文字列のマークアップ escape / 提案コマンドの shlex クォート / CPU 表示 / 提案コマンドが並び順に合うこと / `COMMAND_BY_SORT` が唯一の正本であること |
| `test_cpu.py` | 15 | CPU 表示: 2 サンプル目だけを解析する / システム CPU の見出し / top を 2 回サンプルする / アプリ別の CPU 合計 |
| `test_cli_smoke.py` | 20 | 実エントリ（`python -m reshog.cli`）を subprocess で叩く（`--help` / `--version` / 併用制約のエラー / `--sort` / `cpuhog` / entry point の宣言）。版非互換・パース崩れの検出 |
| `test_origin.py` | 23 | PJ 列: `parse_lsof_cwd` / `parse_launchctl_list` / `repo_root`（worktree・submodule）/ `resolve` の判定順 / 表示分を 1 回の lsof で引くこと / 表・JSON |
| `test_started.py` | 18 | 起動列: `parse_etime_seconds`（`[[dd-]hh:]mm:ss`）/ `parse_ps_etime` / 「いま − 経過」/ 表・JSON |
| `test_project_totals.py` | 15 | `--project`: PJ 別の合計と順位 / PJ 不明を順位に混ぜず別に合計 / 全プロセスを 1 回の lsof で引くこと / PJ 列と同じ表記（`origin.label`）/ `bucket_processes` を `--group` と共有 / 表・JSON |
| `test_claude_sessions.py` | 35 | `--project` の Claude Code のセッション: `claude.is_claude`（本体だけ・MCP サーバー等の子は当てない）/ `session_file`（`CLAUDE_CONFIG_DIR`・既定の `~/.claude`）/ `parse_env_value`（別名の変数に当てない）/ `parse_tmux_panes` / `parse_claude_session`（ペイン ID を番号へ・直せなければ元の値・セッション名が違うペインは使わない・tmux 外・pid が違えば捨てる・時刻が無い・読めない）/ Claude Code の本体にだけ付く / ps と tmux は 1 回ずつ・無ければ叩かない / 表（状態・経過・tmux、1 セッション 1 行で待機を先に・長く同じ状態のものから、[ ] を書式として読まない、80 桁でも切らずに折り返す、無ければ列を出さない）/ JSON |
| `conftest.py` | — | `cell(rendered, pid, column)`: 描画した表から列名でセルを取る（行のどこかの `-` に当たって素通りするのを防ぐ） |
| `test_launchd_stop.py` | 18 | launchd ジョブの止め方: `origin.launchd_service`（gui / system のドメイン・GUI アプリの自動ラベルと `com.apple.*` は除く）/ `collect.launchd_domain`（root なら system）/ `origin.service_domain`（ラベルに / があってもドメインを取り違えない）/ Apple のジョブも PJ 列はそのまま / PJ がリポ名でもサービス名を持つ / `stop_command`（bootout・shell quote）/ 表の下の案内と戻し方 / `--kill` の警告（確認すれば送る）/ JSON |
| `test_known_processes.py` | 27 | OS のプロセスの説明: `known.describe`（実行ファイル名の完全一致・OS の置き場所の外の同名ファイルを拾わない）/ Spotlight は止めてよいがすぐ起動し直す / Spotlight の mds・mds_stores・mdworker_shared は役割を書き分ける（同じ説明だと「2 つ動いている」と読まれる） / XprotectService は kill せずデベロッパツールへの登録を案内し、効いたかの確認コマンドを添える / 表の行に「ⓘ 用途・止めない」/ 止めてはいけないものは停止の案内を出さない / `--kill` の警告（確認すれば送る） |
| `test_llama_sleep.py` | 37 | llama-server の休止状態: `llama.endpoint`（既定値・`=` 形式・IPv6・引用符の崩れ・他のマシンは問い合わせない）/ `http_get` はプロキシを通さない/ `/props` と `launchctl print` の解析 / `last_transition`（起動し直しで時刻が戻る前の行を使わない）/ 時刻は開始時刻＋経過・ログと食い違えば出さない / 表・JSON / `read_tail` は末尾だけ |
| `test_control.py` | 4 | `control.send_signal`（os.kill をモック・例外→結果コード翻訳）/ `current_pid` |
| `test_churn.py` | 53 | 短命プロセス: 起動元への寄せ方（数え始めから終わりまで動いていた祖先まで辿る・数え始めに写った短命な親を越える・同じ PID は 1 回・自分の ps は数えない・親不明も落とさない）/ 表示名（シェルと env は素通りして中のスクリプト名・値を取るオプションの値と取り違えない）/ 本数と 1 秒あたり / `build_churn`（実際に数えた秒数で割る・本数順・PJ を付ける・数え始めの ps が読めなければ数えない）/ 表（PJ・起動元・中身の「ほか」・表に出ない分の行・launchd の断り・数えられなかった表示・escape）/ JSON（数えられなければ null）/ CPU 順の全表示でだけ数え、集め終えてから画面を消す |
| `test_trend.py` | 40 | 短命プロセスの記録と増加: 記録は毎秒の本数で出どころ（`PJ:起動元`）別・中身の名前別 / 起動元の表記は表と同じ / 1 行の JSON / 下限と倍率を超えたものだけ増加として出す / 過去に無い名前は 0 から / 小さい揺れは出さない / 直近か過去が 0 件なら比べられない（増えていないと区別）/ 窓の外は無視 / 窓の両端は含む / 今より先の時刻は比べず数える / 過去にだけある名前は出さない / 読めない行は数える（タイムゾーンの無い時刻・数でない・負の本数・巨大な整数・深い入れ子・UTF-8 でない行も） / 置き場は環境変数で変えられる / `--record` は 1 回 1 行・数えられなければ書かない / `--trend` の表と「比べられません」/ 書けなければ案内して code 1 / 途中で切れた行の後でも次の回は読める / ほかの表示・`--grep`・`-n`・`--force`・`-y` と併用しない |
| `test_cli_view.py` | 5 | `cli._render_view`: `--watch` はデータを集め終えてから画面を消す（4 種の表示すべて）/ 集約表示は停止の選択肢を返さない |
| `test_structure.py` | 8 | 置き場所の約束: `report.build_*` を呼ぶのは `_render_view` だけ / render に `kind` 引数も表示の種類の文字列との比較も持ち込まない / 文書が名指しする定数が実在する / 実装のファイルに定数・型定義を置かない / 型の置き場に定数を置かない / 同じ値の定数を 2 つの名前で持たない |
| `test_spec_freshness.py` | 7 | 仕様書鮮度チェックの仕組みが揃っていることの構造テスト |
| `test_doc_tree.py` | 1 | 構成ツリー ↔ 実ファイルの双方向照合（漏れ／幽霊）＋2箇所以外への複製検出 |
| `test_doc_facts.py` | 1 | 文書の数値 ↔ コード実値（`--count` 既定・`HIDDEN_GPU_MIN_MB` ・`HIDDEN_GPU_RSS_RATIO` ・`GROUP_SAMPLE_MIN` ・`MAX_CMD`） |
| `test_doc_dedup.py` | 1 | 文書間の再掲（本文で 40 文字以上の同一行が2文書にあれば FAIL） |
| `test_spec_no_history.py` | 1 | 仕様書に変更履歴（日付付きの「変更」「追加」等）が混ざっていないこと |
| `test_doc_test_counts.py` | 1 | この表 ↔ pytest の実際の収集数（行の漏れ・幽霊・件数・合計） |
| `test_directory_readmes.py` | 5 | git 管理下のディレクトリが README.md を持つこと（`.claude` は除外・`.github` は置かない）／ルート README の最初の節が「何をするものか」で冒頭に文があること／除外・黙認がリテラルで書かれていること |
| `test_claude_md_budget.py` | 1 | `CLAUDE.md` と `.claude/rules/` が予算（バイト数）を超えて育っていないこと |
| `test_no_secret_literals.py` | 1 | 追跡ファイルに資格情報・個人ディレクトリパスのリテラルが無いこと（検出器の検体・誤検出の確認つき） |
| `test_all_tests_wired.py` | 7 | pre-commit が全テストを glob で列挙し、pytest 形式と script 形式を振り分けること／どのテストもいずれかのゲートから実行されること |
| `test_src_layers.py` | 6 | `src/reshog/` は 1 ファイル 1 層で、import の向きが層の表どおりであること／直下に層以外を置かない／標準ライブラリと同名のファイルを置かない |
| `test_layer_side_effects.py` | 4 | 副作用のモジュール（`subprocess`・`urllib.request`）とファイルの書き換えを、表に載せたファイルだけが持つこと |
| `test_definitions_live_apart.py` | 4 | 実装のファイルに定数・型を置かないこと（`models.py` は理由つきで黙認）／同じ値の定数を 2 か所に書かない |
| `test_code_shape_ratchet.py` | 2 | コードの形（ファイル・関数の行数・複雑度・直下の本数）が台帳より悪化していないこと（予算超えを増やさない・新しく超えない） |
| `test_code_shape_main_budget.py` | 15 | 予算の定数 BUDGET を main の門より上げられないこと（読めない形も落ちる） |
| `test_code_shape_main_ledger.py` | 19 | 台帳を書き直しても、予算超えの値を main の台帳より上げられないこと（merge の途中・commit 前も含む） |

### ドキュメント整合のテスト

コードを直して**文書だけ古い**状態は、通常のテストが緑でも起こる。閾値を変えたのに
`memory-detection.md` の定数表が古いと「なぜこの警告が出た/出ないか」の説明が実装と食い違う。
**正本＝コード**として機械照合する。

- 構成ツリーは **README を持つディレクトリがそれぞれ自分の直下だけを描く**（上位は1行に畳んで委譲）。
  同じファイル名がツリーに現れるのは1箇所だけなので二重化しない。
- 標準ライブラリのみで動くので、CI では**依存 install より前**に `Doc integrity` として走る
  （install が失敗しても文書のズレは検出できる）。`pytest` でも収集される。
- 層と副作用の検査（`test_src_layers.py`・`test_layer_side_effects.py`・`test_definitions_live_apart.py`）は
  `src/reshog/` の import の向き・副作用の置き場・定数と型の置き場を固定する。表は `architecture.md` の
  「レイヤ構成」と同じ内容で、片方を直したらもう片方も直す。
- コードの形のラチェット（`test_code_shape_ratchet.py`）は、台帳 `docs/metrics/code-shape.json` より悪化した向きだけ落とす。
  測る道具は `scripts/code_shape/`。直したら `python3 scripts/code_shape --update-baseline <直したファイル>` で台帳を下げる。
- 雛形は `~/claude-private/.claude/skills/init/templates/`。他プロジェクトへも同手順で入る。

実行:

```bash
poetry run pytest -q      # テスト
poetry run ruff check .   # lint
poetry run mypy src       # 型チェック
```

## CI（GitHub Actions）

- `.github/workflows/ci.yml`。PR / main への push で `test` ジョブが走る。
  順序は **genesis 監査 → doc 整合 → 依存 install → ruff → mypy → pytest**。
  前 2 つは標準ライブラリだけで動くので install より前に置く（install が失敗しても検出できる）。
- **genesis 監査**（`scripts/check-main-genesis.sh`）: main の履歴ルートが「初回 scaffold のみ・1 個」
  であることをサーバ側で常時検証する。ローカルの pre-commit フックは人手・別マシン・別ツール由来の
  直コミットを見られないため、太い初回コミット・複数ルート（unrelated histories の接ぎ木）を CI で落とす。
  この検査には全履歴が要るので `checkout` は `fetch-depth: 0`。
- main 保護 ruleset で `test` を必須チェックにしており、緑にならないとマージできない
  （`pull_request` / `non_fast_forward` / `required_status_checks` の 3 ルール）。
- **auto-merge**（`.github/workflows/auto-merge.yml`）: PR が開かれると `gh pr merge --auto --squash`
  を予約する。`types` に `edited` / `synchronize` を含めるのは、base を後から向け直した PR と、
  既に開いていて `opened` を二度と出さない PR を取りこぼさないため（予約が付かないと、CI 緑・
  衝突なしのまま**無反応で入らない**。エラーが出ないので気づけない）。`--auto` は冪等。
- **ブランチ掃除**（`.github/workflows/cleanup-merged-branches.yml`）: `GITHUB_TOKEN` 起点の自動マージは
  後続イベントを発火しないため `--delete-branch` も `delete_branch_on_merge` も効かない。
  schedule はこの抑制の対象外なので、そちらで消す。
- 自動マージのトグルは `scripts/automerge.sh`（`on` / `off` / `status`）。`on` は `allow_auto_merge` と
  `delete_branch_on_merge` を両方立て、`status` は両方を表示する。

## 仕様書鮮度チェック（pre-commit）

- `scripts/check-spec-freshness.sh` が、監視対象コード（`WATCH_PATTERNS`）を変更したのに
  `docs/specification/` を更新していないコミットをブロックする。
- 有効化は `.githooks/` を `core.hooksPath` に設定する方式（husky は使わない）。
  （init の標準は `core.hooksPath` を使わず `.git/hooks` から連鎖で呼ぶ形で、この案内との差は未解決。`docs/devlog.md` の未決に記録している）
  **別クローンでは `git config core.hooksPath .githooks` を再実行する必要がある**（README のセットアップ手順参照）。
- 仕様変更でない場合は `git commit --no-verify` でスキップ可能。
- 同じ pre-commit が `tests/test_*.py` を glob で全部流す（pytest 形式は `uv run --with pytest pytest`、
  script 形式は `uv run python <file>`。振り分けは `test_all_tests_wired.py` が固定する）。
  このリポジトリの dev 依存は Poetry の group にあり uv は読まないので、pytest だけ `--with` で足す。
  `uv` が PATH に無い環境ではテストを飛ばして警告を出す（main 保護と仕様鮮度の門は先に済む）。

## 自動マージ

PR を作るだけで「CI 緑 → 自動マージ → ブランチ削除」まで無人で進む。

| ワークフロー | 役割 |
|---|---|
| `.github/workflows/auto-merge.yml` | PR の open / reopen / ready_for_review で auto-merge を予約（draft は除外） |
| `.github/workflows/cleanup-merged-branches.yml` | マージ済みブランチを毎日 00:00 JST に削除 |

前提として、リポジトリ設定の `allow_auto_merge` と main 保護 ruleset の
`required_status_checks`（CI のジョブ名）を有効にしてある。**必須チェックが無いと
`--auto` は待つ対象が無く即マージになる**ため、両方揃って初めて「緑を待つ」動作になる。

掃除を別ワークフローに分けているのは、`GITHUB_TOKEN` 起点のマージが
`push` / `pull_request closed` を発火せず、`--delete-branch` も
`delete_branch_on_merge` も効かないため（schedule はこの制約を受けない）。

## コードの形の門と main の台帳

門は台帳を枝の分かれ目（`origin/main` との merge-base）の台帳とも比べ、予算超えの値の上昇と新しい予算超えを落とす
（台帳を書き直しても通らない）。門を流す CI の job は checkout に `fetch-depth: 0` が要る。
予算の定数 BUDGET も分かれ目の門より上げられない（下げる・同じは通る。直下のリテラルの代入で書かないと落ちる）。検査は `test_code_shape_main_budget.py`。
