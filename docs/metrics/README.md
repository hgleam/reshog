# docs/metrics

計測の台帳。コードの形のラチェットの台帳と、複雑度監査の計測結果が入る。

- **置くもの**: `code-shape.json`（導入時の実測値。予算を超えている借金も、そのまま写してある。測る道具は `scripts/code_shape/`、合否は `tests/test_code_shape_ratchet.py`）・`complexity-YYYYMMDD.json`（複雑度監査の計測結果）
- **置かないもの**: 手で書く文書（`code-shape.json` は `python3 scripts/code_shape --update-baseline <直したファイル>` で、直した入れ物の行だけ書き直す）

## ディレクトリ構成

```
docs/metrics/
├── README.md                  # この文書
├── code-shape.json            # コードの形の台帳
└── complexity-20260929.json   # 複雑度監査の計測結果（2026-09-29）
```

台帳を書き直しても、予算超えの値は上げられない。門は台帳を枝の分かれ目（`origin/main` との merge-base）の
台帳と比べ、予算超えの値の上昇と新しい予算超え（改名で鍵が変わったものを含む）を落とす。直し方は分割か削減。
予算の定数 BUDGET も分かれ目の門より上げられない（下げる・同じは通る。直下のリテラルの代入で書かないと落ちる）。検査は `tests/test_code_shape_main_budget.py`。
読めないファイルを台帳へ足すこと（fixture や改名も）も落とし、台帳の置き場を移しても元の台帳と比べる。
比較が効くのは PR の段（main への push では分かれ目が自分自身になる）。
