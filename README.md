# rss

各種サイトの無料エピソード・記事を取得し、Atom フィードとして配信するジェネレーター群。

配信先は従来どおり各 `hanwarai/*-rss` リポジトリの GitHub Pages で、**購読 URL は変わらない**。
それらのリポジトリはフィードの置き場所だけを持ち、コードと依存はすべてここにある。

```
src/rsskit/     全サイト共通の処理 (HTTP セッション / feed.csv / index の生成)
sites/<name>/   サイトごとのスクレイパ、feed.csv、テンプレート
tests/          pytest
tools/          運用台本
```

## Commands

```bash
uv sync --all-extras          # 依存インストール
uv run pytest                 # テスト (カバレッジ 80% 未満で失敗)
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run python -m sites.<name> # 単一サイトのフィード生成
tools/fleet-health.sh         # 配信中のフィードが非空かを一括点検

# 生成物を公開中のフィードと突き合わせる (退行があれば exit 1)
uv run python tools/diff_published.py sites/<name> https://hanwarai.github.io/<repo>
```
