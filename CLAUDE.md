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

# 配信中のフィードが非空か、滞留している PR・Issue を一括点検する。複数フィード型は
# index のリンクを辿って entry を合計し、index にあるのに取れないフィードを「欠落」と出す。
# deploy の直後は新旧のファイルが混ざった過渡値が読めるので、run の完了を待ってから回す
tools/fleet-health.sh

# 生成物を公開中のフィードと突き合わせる。公開版にあった feed・entry・index のリンクが
# 消えたか、作品名・entry の title / link が変わっていれば exit 1。新着は成否に影響しない。
# entry の updated と本文は見ない。サイトを移植したら本番差し替え前に必ず回す。
# 配信の常時ゲートにはしない (無料期間が終わった entry が正当に消え、そのたびに deploy が止まる)
# ok 行の「entry N 件を照合」が全フィードで 0 なら、公開版がすでに壊れていて照合は空振り
# (fleet-health では FEED 列が「空」になる)
uv run python tools/diff_published.py sites/<name> https://hanwarai.github.io/<repo>

# テストが要所を検査しているかを、わざと壊して確かめる。SURVIVED が出たらテストを足す
uv run python tools/mutate.py tools/mutations/<name>.json

# bigcomics を生成して配信リポの feeds/ に push する。1 作品も取れなかったときは push せず exit 1
# (seed があると index は書けてしまうため)。定期実行は後者のラッパーを呼ぶ。ラッパーは
# ~/.cache/bigcomics-routine 下の専用 clone を origin/main に合わせてから前者を走らせる
uv run python -m tools.publish_bigcomics <hanwarai/bigcomics-rss のチェックアウト>
tools/bigcomics-routine.sh

# bigcomics の定期実行を Mac の launchd に登録する・時刻を待たずに 1 回動かす・外す。
# 台本はコピーして登録するので、tools/bigcomics-*.sh を変えたら install し直す
uv run python -m tools.bigcomics_launchd install
uv run python -m tools.bigcomics_launchd run
uv run python -m tools.bigcomics_launchd uninstall
```

## Architecture

```
sites/<name>/feed.csv → sites/<name>/scraper.py → sites/<name>/feeds/*.xml + index.html → 各リポの Pages
                              ↑
                        src/rsskit/ (共通)
```

- `src/rsskit/http.py` — `create_session()`。UA と Retry をここで一元管理
- `src/rsskit/feedcsv.py` — `feed.csv` の読み取り。ID は `fullmatch` で検証する
- `src/rsskit/index.py` — index の生成と、**取得失敗時に既存フィードから作品名を読み戻す経路**
- `src/rsskit/atom.py` — `AtomFeedWithMedia`。item の `media_thumbnail` を `<media:thumbnail>` で書く
- `sites/<name>/scraper.py` — サイト固有の取得処理と `main(feed_list=, feeds_dir=)`。パスは `Path(__file__)` 基準で、CWD に依存しない
- `sites/<name>/__main__.py` — logging の設定と `main()` の呼び出しだけ
- `sites/<name>/feed.csv`、`templates/index.html` — 配信対象の ID と index のテンプレート
- `tests/<name>/` — サイトごとのテスト (`__init__.py` を置く。置かないと各サイトの同名テストが衝突する)

移植済み: `comic_walker` (配信先 hanwarai/comic-walker-rss)、`tver` (hanwarai/tver-rss)、`yanmaga` (hanwarai/yanmaga-rss)、`saitama_np` (hanwarai/saitama-np-rss)、`magazinepocket` (hanwarai/magazinepocket-rss)、`free_only` (hanwarai/free-only-rss)、`to_corona_ex` (hanwarai/to-corona-ex-rss)、`bigcomics` (hanwarai/bigcomics-rss)、`saitama_culture` (hanwarai/saitama-culture-rss)、`manga_one` (hanwarai/manga-one-rss)、`alphapolis` (hanwarai/alphapolis-rss)

`bigcomics` は上流の WAF (CloudFront) が Actions の IP も Claude のクラウド環境の IP も 403 で弾く (2026-12-13 に両方確認。手元の家庭回線からは取れる)。そのため取得は、ユーザーの Mac の launchd (`com.hanwarai.bigcomics-rss`、毎日 9 時と 21 時) が `tools/bigcomics-routine.sh` を呼んで行い、bigcomics-rss の `feeds/` にコミットして push する。失敗すると Mac に通知を出し、ログは `~/Library/Logs/bigcomics-rss.log` に残る。bigcomics-rss の Actions は取得せず、コミット済みの `feeds/` を Pages に出すだけ。Mac が止まっている間は更新も止まる

新規: `manga_up` (配信先 hanwarai/manga-up-rss)。作品ページの RSC ペイロード (`self.__next_f.push`) から話の一覧を読み、Web で今すぐ無料の話 (`publishingStatus == 3`) だけを載せる。話に公開日が無いため、entry の日付は前回のフィードに載った日を引き継ぎ、初めて見えた話は実行時刻になる。seed が無いと全話の日付がその回の時刻に揃う

**単一フィード型** (`saitama_np`、`saitama_culture`、`free_only`) は `feed.csv` を持たず、フィードを 1 本だけ書く (saitama_np と saitama_culture は `feed.xml`、free_only は `rss.xml` と、それを案内する index.html)。seed も不要で、全件取れなかったら run ごと落として前回の deploy を残す

## Gotchas

- **`render_index()` は entries が空なら何も書かず `ValueError` で止まる**（既存 index の有無を問わない）。上流が全件エラーを返したときに空の index が deploy され、購読者から全フィードが消えるのを防ぐ。CI の `feeds/` は毎回空から始まるので、「既存があるときだけ止める」では発火しない。`resolve_index_entries()` と対で使い、seed 済みフィードは index に残すこと
- 配信ワークフローは走る前に公開中のフィードを curl で `sites/<name>/feeds/` に seed する。`feeds/` は追跡していないので checkout 直後は空で、seed が無いと取得に失敗したフィードが 404 になる。seed 対象は `feed.csv` の ID に限る（グロブで拾うと `feed.csv` から消した作品が復活する）
- **ID の正規表現と seed の ID の絞り込みは対**。comic_walker は `KC_\d+_S` と seed の `KC_*_S`、tver は `sr[0-9a-z]+`、yanmaga は `[A-Za-z0-9_-]+`、magazinepocket と to_corona_ex と manga_up と manga_one と alphapolis は `[0-9]+` (manga_one の seed は 1 列目の作品 ID)、bigcomics は `[0-9a-f]{13}`。片方だけ広げると、`feed.csv` に足した作品が生成されるのに seed されない（またはその逆）
- **403 は Retry の `status_forcelist` に入れない**。上流の WAF が IP で弾いているときはリトライしても通らず実行時間だけ伸びる
- **`.py` の日本語コメントで全角括弧（）を使わない**。ruff の RUF002 / RUF003 が弾く。半角 () を使うこと（Markdown は lint 対象外）
- `pyproject.toml` を編集したら必ず `uv lock` して `uv.lock` も一緒にコミットする。CI は `uv sync --locked`
- `playwright` は `browser` extra。既定の install に入れない。使うのは `alphapolis` だけ (AWS WAF の JS チャレンジを Chromium で通す)。その配信では `uv sync --locked --extra browser` と `uv run playwright install --with-deps chromium` が要る。テストはブラウザを起動しない (fixture の HTML は手元の Chromium で取った実ページ)
