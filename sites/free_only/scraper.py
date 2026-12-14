"""GigaViewer で動く 12 のウェブマンガサイトのシリーズ一覧を巡回し、各シリーズの `?free_only=1`
付き RSS URL を 1 本の Atom フィード (feeds/rss.xml) と HTML 索引
(feeds/index.html) にまとめる。

出版社ごとに parse_* 関数を 1 つ持つ構成にしてある。上流の HTML が変わったら
その 1 関数だけを直せばよく、フィクスチャを使ったテストもそこだけで閉じる。
セレクタや ID の取り出し方を共通テーブルに畳まないのは意図的で、
出版社ごとの差 (`%2F` エンコード済み URL と生の `/` など) を残すため。
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import feedgenerator
from bs4 import BeautifulSoup, Tag
from jinja2 import Environment, FileSystemLoader

from rsskit import DEFAULT_TIMEOUT, create_session

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence

    import requests

logger = logging.getLogger(__name__)

PACKAGE_DIR = Path(__file__).resolve().parent
# feed.csv を持たない単一フィード型。公開 URL は <Pages>/rss.xml
OUTPUT_DIR = PACKAGE_DIR / "feeds"
TEMPLATE_DIR = PACKAGE_DIR / "templates"
SITE_URL = "https://hanwarai.github.io/free-only-rss/"
# index から案内する姉妹リポの index。(表示名, リポ名)。saitama-np と saitama-culture は
# feed.xml だけで index が無い (Pages のルートは 404) ので載せない
OTHER_INDEXES: tuple[tuple[str, str], ...] = (
    ("カドコミ", "comic-walker-rss"),
    ("マガポケ", "magazinepocket-rss"),
    ("ヤンマガWeb", "yanmaga-rss"),
    ("マンガワン", "manga-one-rss"),
    ("マンガUP!", "manga-up-rss"),
    ("ビッコミ", "bigcomics-rss"),
    ("コロナEX", "to-corona-ex-rss"),
    ("アルファポリス", "alphapolis-rss"),
    ("TVer", "tver-rss"),
)

# 全エントリ共通の固定日付。このフィードは「新着シリーズ」を知らせるものではなく
# シリーズ別購読 URL のカタログなので、日付が動いてリーダーに再取得させたくない
UPDATED_DATE = datetime(2025, 1, 1)  # noqa: DTZ001

# コミックガルドの li が持つ唯一のクラス。`s{series_id}` は series id 由来で
# ビルドハッシュではないため、CSS Modules 化した現行 HTML で唯一安定した足場
GARDO_ID_CLASS = re.compile(r"^s([0-9]+)$")
SERIES_THUMBNAIL = re.compile("series-thumbnail")


@dataclass(frozen=True)
class Series:
    series_id: str
    title: str


@dataclass(frozen=True)
class Publisher:
    label: str
    list_url: str
    feed_host: str
    parse: Callable[[str], list[Series]]

    def feed_url(self, series_id: str) -> str:
        # `?free_only=1` がこのサイトの本体
        return f"{self.feed_host}/rss/series/{series_id}?free_only=1"


# 以下のヘルパーは「見つからなければ LookupError」で統一している。セレクタが上流の
# 変更で外れたことを None 混じりのエントリとして通さず、その出版社の取得失敗として
# scrape() に握らせるため
def find_tag(element: Tag, name: str, **attrs: Any) -> Tag:  # noqa: ANN401
    found = element.find(name, **attrs)
    if isinstance(found, Tag):
        return found
    msg = f"<{name}> が見つからない: {element!s:.120}"
    raise LookupError(msg)


def find_text(element: Tag, name: str, **attrs: Any) -> str:  # noqa: ANN401
    return find_tag(element, name, **attrs).text.strip()


def get_text(found: object, context: Tag) -> str:
    if isinstance(found, Tag):
        return found.text.strip()
    msg = f"見出しが見つからない: {context!s:.120}"
    raise LookupError(msg)


def get_attr(element: Tag, name: str) -> str:
    value = element.get(name)
    if isinstance(value, str):
        return value
    msg = f"属性 {name} が見つからない: {element!s:.120}"
    raise LookupError(msg)


def img_attr(element: Tag, name: str) -> str:
    return get_attr(find_tag(element, "img"), name)


def class_group(element: Tag, pattern: re.Pattern[str]) -> str:
    classes: str | list[str] = element.get("class") or []
    tokens = classes.split() if isinstance(classes, str) else classes
    for token in tokens:
        matched = pattern.fullmatch(token)
        if matched:
            return matched.group(1)
    msg = f"{pattern.pattern} に一致するクラスがない: {element!s:.120}"
    raise LookupError(msg)


def id_from_url(url: str, separator: str) -> str:
    # 区切りが `%2F` と `/` の 2 種類あるのは上流がそれぞれそう出しているため。
    # どちらかに正規化しないこと
    return url.rsplit(separator, maxsplit=1)[-1].split("-", maxsplit=1)[0]


def dedupe(series: Iterable[Series]) -> list[Series]:
    # 一覧ページによっては同じシリーズをおすすめ枠と五十音順枠の両方に出す。初出の順序は保つ
    unique: dict[str, Series] = {}
    for item in series:
        unique.setdefault(item.series_id, item)
    return list(unique.values())


def parse_comic_days(html: str) -> list[Series]:
    soup = BeautifulSoup(html, "html.parser")
    return dedupe(
        Series(get_attr(item, "data-series-id"), find_text(item, "h4", class_="daily-series-title"))
        for item in soup.find_all("li", class_="daily-series-item")
    )


def parse_shonenjumpplus(html: str) -> list[Series]:
    soup = BeautifulSoup(html, "html.parser")
    return dedupe(
        Series(id_from_url(img_attr(item, "data-src"), "%2F"), find_text(item, "h2"))
        for item in soup.find_all("li", class_="series-list-item")
    )


def parse_sunday_webry(html: str) -> list[Series]:
    soup = BeautifulSoup(html, "html.parser")
    return dedupe(
        Series(id_from_url(img_attr(item, "data-src"), "%2F"), find_text(item, "h4"))
        for item in soup.find_all("li", class_="webry-series-item")
    )


def parse_tonarinoyj(html: str) -> list[Series]:
    soup = BeautifulSoup(html, "html.parser")
    return dedupe(
        Series(get_attr(item, "id").replace("series-", ""), find_text(item, "h4", class_="title"))
        for item in soup.find_all("li", class_="subpage-table-list-item")
    )


def parse_kuragebunch(html: str) -> list[Series]:
    soup = BeautifulSoup(html, "html.parser")
    return dedupe(
        Series(id_from_url(img_attr(item, "data-src"), "%2F"), find_text(item, "h4"))
        for item in soup.find_all("li", class_="page-series-list-item")
    )


def parse_comic_gardo(html: str) -> list[Series]:
    soup = BeautifulSoup(html, "html.parser")
    return dedupe(
        Series(class_group(item, GARDO_ID_CLASS), find_text(item, "h5"))
        for item in soup.find_all("li", class_=GARDO_ID_CLASS)
    )


def parse_comic_action(html: str) -> list[Series]:
    soup = BeautifulSoup(html, "html.parser")
    return dedupe(
        Series(id_from_url(img_attr(item, "src"), "%2F"), find_text(item, "h3"))
        for item in soup.find_all("li", class_=re.compile("^SeriesListItem_item__"))
    )


def parse_comic_earthstar(html: str) -> list[Series]:
    soup = BeautifulSoup(html, "html.parser")
    return dedupe(
        Series(id_from_url(img_attr(item, "src"), "/"), find_text(item, "h3"))
        for item in soup.select("ul[class^=SeriesList_series_list__] li")
    )


def parse_ichicomi(html: str) -> list[Series]:
    soup = BeautifulSoup(html, "html.parser")
    return dedupe(
        Series(id_from_url(img_attr(item, "src"), "%2F"), find_text(item, "h4"))
        for item in soup.find_all("div", class_=re.compile("^Series_series__"))
    )


def parse_comic_zenon(html: str) -> list[Series]:
    soup = BeautifulSoup(html, "html.parser")
    return dedupe(
        Series(
            # 看板作品の枠は先頭の img が看板アイコン。サムネイルは img-wrapper の中
            id_from_url(img_attr(find_tag(item, "div", class_="img-wrapper"), "data-src"), "%2F"),
            # find ではなく find_next。看板作品の枠は入れ子が崩れていて、html.parser では
            # 見出しが要素の外 (直後の兄弟) に出る。find_next は子孫から先に探すので
            # 通常の枠では自分の見出しを拾う
            get_text(item.find_next("h4", class_="item-series-title"), item),
        )
        for item in soup.find_all("div", class_="series-item")
    )


def parse_magcomi(html: str) -> list[Series]:
    soup = BeautifulSoup(html, "html.parser")
    return dedupe(
        Series(
            # Next.js の img は先頭 2 つがプレースホルダで、本物は noscript の中
            id_from_url(get_attr(find_tag(item, "img", src=SERIES_THUMBNAIL), "src"), "%2F"),
            find_text(item, "h3"),
        )
        for item in soup.find_all("li", class_=re.compile("^SeriesItem_series_item__"))
    )


def parse_comicbunch_kai(html: str) -> list[Series]:
    soup = BeautifulSoup(html, "html.parser")
    return dedupe(
        Series(
            id_from_url(img_attr(item, "src"), "%2F"),
            find_text(item, "p", class_=re.compile("^SeriesItem_title__")),
        )
        for item in soup.find_all("li", class_=re.compile("^SeriesList_series_item_wrapper__"))
    )


PUBLISHERS: tuple[Publisher, ...] = (
    Publisher(
        "COMIC DAYS", "https://comic-days.com/series", "https://comic-days.com", parse_comic_days
    ),
    Publisher(
        "少年ジャンプ＋",  # noqa: RUF001 -- 全角のプラスが正式名。index の見出しに出る
        "https://shonenjumpplus.com/series",
        "https://shonenjumpplus.com",
        parse_shonenjumpplus,
    ),
    Publisher(
        "サンデーうぇぶり",
        "https://www.sunday-webry.com/series",
        "https://www.sunday-webry.com",
        parse_sunday_webry,
    ),
    Publisher(
        "となりのヤングジャンプ",
        "https://tonarinoyj.jp/series",
        "https://tonarinoyj.jp",
        parse_tonarinoyj,
    ),
    Publisher(
        "くらげバンチ",
        "https://kuragebunch.com/series/kuragebunch",
        "https://kuragebunch.com",
        parse_kuragebunch,
    ),
    Publisher(
        "コミックガルド",
        "https://comic-gardo.com/series",
        "https://comic-gardo.com",
        parse_comic_gardo,
    ),
    Publisher(
        "Webアクション",
        "https://comic-action.com/series",
        "https://comic-action.com",
        parse_comic_action,
    ),
    Publisher(
        "コミック アース・スター",
        "https://comic-earthstar.com/series",
        "https://comic-earthstar.com",
        parse_comic_earthstar,
    ),
    Publisher("一迅プラス", "https://ichicomi.com/series", "https://ichicomi.com", parse_ichicomi),
    Publisher(
        "ゼノンプラス",
        "https://comic-zenon.com/series",
        "https://comic-zenon.com",
        parse_comic_zenon,
    ),
    Publisher("マグコミ", "https://magcomi.com/series", "https://magcomi.com", parse_magcomi),
    Publisher(
        "コミックバンチKai",
        "https://comicbunch-kai.com/series",
        # 一覧はバンチKai にあるが、作品と RSS はくらげバンチのホストで配信している
        "https://kuragebunch.com",
        parse_comicbunch_kai,
    ),
)

# 出版社ごとの取得結果。None は取得失敗 (例外)、空リストは 0 件 (selector 脱落)
ScrapeResult = list[tuple[Publisher, list[Series] | None]]


def new_session() -> requests.Session:
    # 上流が既定の python-requests UA を弾くため空文字を送る (旧 free-only-rss から引き継ぎ)
    return create_session(user_agent="")


def fetch(session: requests.Session, url: str) -> str:
    response = session.get(url, timeout=DEFAULT_TIMEOUT)
    # エラーページを HTML として食わせると 0 件になり「selector が外れた」と
    # 誤診する。HTTP エラーは取得失敗としてここで分ける
    response.raise_for_status()
    return response.text


def scrape(session: requests.Session, publisher: Publisher) -> list[Series] | None:
    try:
        return publisher.parse(fetch(session, publisher.list_url))
    except Exception as error:
        logger.exception("%s: %s", publisher.label, type(error).__name__)
        return None


def collect(session: requests.Session, publishers: Sequence[Publisher]) -> ScrapeResult:
    return [(publisher, scrape(session, publisher)) for publisher in publishers]


def build_feed(results: ScrapeResult) -> tuple[feedgenerator.Atom1Feed, list[dict[str, Any]]]:
    rss = feedgenerator.Atom1Feed(
        title="free-only-rss", link=SITE_URL, description="", language="ja"
    )
    sites: list[dict[str, Any]] = []
    for publisher, series_list in results:
        if series_list is None:
            continue
        feeds = []
        for series in series_list:
            url = publisher.feed_url(series.series_id)
            rss.add_item(
                unique_id=series.series_id,
                title=series.title,
                link=url,
                description="",
                content="",
                updateddate=UPDATED_DATE,
            )
            feeds.append({"title": series.title, "url": url})
        sites.append({"title": publisher.label, "feeds": feeds})
    return rss, sites


def report(results: ScrapeResult, *, github_actions: bool = False) -> list[str]:
    # scrape() は例外しか握らないので「selector が外れて 0 件」は素通りする。
    # 1 社壊れても残りの配信は続けたいので run は落とさず、警告として可視化するに留める
    problems = []
    for publisher, series_list in results:
        count = 0 if series_list is None else len(series_list)
        logger.info("%s: %d series", publisher.label, count)
        if count:
            continue
        if series_list is None:
            reason = "取得失敗 — 上のエラーを参照"
        else:
            reason = "0 件 — selector が上流の HTML 変更で外れた可能性"
        problems.append(publisher.label)
        logger.warning("%s: %s", publisher.label, reason)
        if github_actions:
            # Actions のアノテーションは stdout の書式でしか拾われない
            print(f"::warning title={publisher.label}::{reason}")
    return problems


def write_outputs(
    rss: feedgenerator.Atom1Feed, sites: Sequence[dict[str, Any]], output_dir: Path
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    with (output_dir / "rss.xml").open("w", encoding="utf-8") as feed_file:
        rss.write(feed_file, "utf-8")

    jinja_env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)), autoescape=True)
    rendered = jinja_env.get_template("index.html").render(sites=sites, other_indexes=OTHER_INDEXES)
    (output_dir / "index.html").write_text(rendered, encoding="utf-8")


def main(*, output_dir: Path = OUTPUT_DIR) -> None:
    results = collect(new_session(), PUBLISHERS)
    rss, sites = build_feed(results)
    report(results, github_actions=os.getenv("GITHUB_ACTIONS") == "true")
    # 単一フィード型は seed を持たない。全社 0 件で書くと deploy で公開中のカタログが
    # 空に上書きされるので、run ごと落として前回の deploy を残す。1 社の欠落は許す
    if not rss.items:
        msg = "全出版社で 0 件 — 書き出さずに中断した"
        raise RuntimeError(msg)
    write_outputs(rss, sites, output_dir)
