# CLAUDE.md

## Overview

各種サイトの無料エピソード・記事を Atom フィードとして配信するジェネレーター群。
配信先は各 `hanwarai/*-rss` リポジトリの GitHub Pages で、購読 URL は従来のまま。
それらのリポジトリはフィードの置き場所だけを持ち、コードと依存はすべてここにある。

## Commands

```bash
uv sync --all-extras              # 依存インストール
uv run pytest                     # テスト (カバレッジ 80% 未満で失敗)
uv run ruff check . && uv run ruff format --check .
uv run mypy                       # 対象は [tool.mypy] files に定義。引数は渡さない
uv run python -m sites.<name>     # 単一サイトのフィード生成
uv run pre-commit install         # コミット時に上記をまとめて走らせる

# 配信中のフィードが非空か、滞留している PR・Issue を一括点検する
tools/fleet-health.sh
```

## Architecture

```
sites/<name>/feed.csv → sites/<name>/__main__.py → feeds/*.xml + index.html → 各リポの Pages
                              ↑
                        src/rsskit/ (共通)
```

- `src/rsskit/http.py` — `create_session()`。UA と Retry をここで一元管理
- `src/rsskit/feedcsv.py` — `feed.csv` の読み取り。ID は `fullmatch` で検証する
- `src/rsskit/index.py` — index の生成と、**取得失敗時に既存フィードから作品名を読み戻す経路**
- `sites/<name>/` — サイト固有のスクレイパ、`feed.csv`、`templates/`

## Gotchas

- **`render_index()` は entries が空なら何も書かず `ValueError` で止まる**（既存 index の有無を問わない）。上流が全件エラーを返したときに空の index が deploy され、購読者から全フィードが消えるのを防ぐ。CI の `feeds/` は毎回空から始まるので、「既存があるときだけ止める」では発火しない。`resolve_index_entries()` と対で使い、seed 済みフィードは index に残すこと
- 配信ワークフローは走る前に公開中の `feeds/*.xml` を curl で seed する。`feeds/` は追跡していないので checkout 直後は空で、seed が無いと取得に失敗したフィードが 404 になる。seed 対象は `feed.csv` の ID に限る（グロブで拾うと `feed.csv` から消した作品が復活する）
- **403 は Retry の `status_forcelist` に入れない**。上流の WAF が IP で弾いているときはリトライしても通らず実行時間だけ伸びる
- **`.py` の日本語コメントで全角括弧（）を使わない**。ruff の RUF002 / RUF003 が弾く。半角 () を使うこと（Markdown は lint 対象外）
- `pyproject.toml` を編集したら必ず `uv lock` して `uv.lock` も一緒にコミットする。CI は `uv sync --locked`
- `playwright` は `browser` extra。既定の install に入れない
