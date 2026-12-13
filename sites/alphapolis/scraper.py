"""アルファポリスの公式漫画の無料話を、作品ごとの Atom フィードにする。"""

from __future__ import annotations

import json
import logging
import re
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

import feedgenerator
from bs4 import BeautifulSoup, Tag
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from rsskit import read_feed_ids, render_index, resolve_index_entries

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from contextlib import AbstractContextManager

    from playwright.sync_api import BrowserContext

logger = logging.getLogger(__name__)

BASE_URL = "https://www.alphapolis.co.jp"
# 配信ワークフローの seed は同じ規則で feed.csv の ID を拾う。片方だけ広げないこと
FEED_ID_RE = re.compile(r"[0-9]+")

PACKAGE_DIR = Path(__file__).resolve().parent
FEED_LIST_PATH = PACKAGE_DIR / "feed.csv"
FEEDS_DIR = PACKAGE_DIR / "feeds"
TEMPLATE_DIR = PACKAGE_DIR / "templates"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
TOC_ID = "app-official-manga-toc"
NAVIGATION_TIMEOUT_MS = 30_000
HTTP_SERVER_ERROR = 500
UPTIME_DATE_RE = re.compile(r"(\d{4})\.(\d{1,2})\.(\d{1,2})")
JST = timezone(timedelta(hours=9))


@dataclass(frozen=True)
class Episode:
    episode_no: int
    title: str
    pubdate: datetime
    link: str


@dataclass(frozen=True)
class Comic:
    title: str
    description: str
    image_url: str | None
    episodes: list[Episode]


def comic_url(feed_id: str) -> str:
    return f"{BASE_URL}/manga/official/{feed_id}"


def fetch_page(context: BrowserContext, url: str) -> str | None:
    """WAF の認可 cookie を得たうえで、サーバー描画の HTML を返す。

    アルファポリスは AWS WAF の JS チャレンジを返すので requests では読めない。
    Chromium でいったん開いてチャレンジを通し、同じ context の request で取り直す。
    page.content() を使わないのは、話の一覧の JSON が SPA の hydration で DOM から
    消えるため。5xx と操作の失敗は 1 回だけやり直し、4xx は諦める。
    """
    for attempt in (1, 2):
        page = context.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT_MS)
            page.wait_for_selector(f"#{TOC_ID}", timeout=NAVIGATION_TIMEOUT_MS)
            response = context.request.get(url)
        except PlaywrightError as exc:
            logger.warning("browser error on %s (attempt %d): %s", url, attempt, exc)
            continue
        finally:
            page.close()
        if response.ok:
            return response.text()
        logger.warning("%s for %s (attempt %d)", response.status, url, attempt)
        if response.status < HTTP_SERVER_ERROR:
            return None
    return None


@contextmanager
def browser_fetcher() -> Iterator[Callable[[str], str | None]]:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            context = browser.new_context(user_agent=USER_AGENT, locale="ja-JP")
            yield partial(fetch_page, context)
        finally:
            browser.close()


def parse_episode(raw: dict[str, Any]) -> Episode | None:
    if not (raw.get("rental") or {}).get("isFree"):
        return None
    episode_no = raw.get("episodeNo")
    title = raw.get("mainTitle") or raw.get("shortTitle")
    url_path = raw.get("url")
    match = UPTIME_DATE_RE.search(raw.get("upTime") or "")
    if episode_no is None or not title or not url_path or match is None:
        return None
    try:
        year, month, day = (int(part) for part in match.groups())
        pubdate = datetime(year, month, day, tzinfo=JST)
    except ValueError:
        return None
    return Episode(episode_no=episode_no, title=title, pubdate=pubdate, link=BASE_URL + url_path)


def extract_free_episodes(soup: BeautifulSoup) -> list[Episode]:
    # 話の一覧は HTML ではなく、この div の中の JSON で届く
    container = soup.find("div", id=TOC_ID)
    script = container.find("script", type="application/json") if container else None
    if not isinstance(script, Tag) or not script.string:
        return []
    try:
        data = json.loads(script.string)
    except json.JSONDecodeError as exc:
        logger.warning("episode JSON decode failed: %s", exc)
        return []
    episodes = (parse_episode(raw) for raw in data.get("episodes", []))
    return [episode for episode in episodes if episode is not None]


def parse_comic(html: str) -> Comic | None:
    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1")
    outline = soup.find("div", class_="outline")
    if h1 is None or outline is None:
        return None
    banner = soup.find("div", class_="manga-bigbanner")
    image = banner.find("img") if isinstance(banner, Tag) else None
    image_url = image.get("src") if isinstance(image, Tag) else None
    return Comic(
        title=h1.text.strip(),
        description=outline.text.strip(),
        image_url=str(image_url) if image_url else None,
        episodes=extract_free_episodes(soup),
    )


def write_feed(feed_id: str, comic: Comic, feeds_dir: Path) -> None:
    feed = feedgenerator.Atom1Feed(
        title=comic.title,
        link=comic_url(feed_id),
        description=comic.description,
        language="ja",
        image=comic.image_url,
    )
    for episode in comic.episodes:
        feed.add_item(
            # 公開中のフィードと同じ bare な話番号。変えるとリーダーが全話を新着として出し直す
            unique_id=str(episode.episode_no),
            title=episode.title,
            link=episode.link,
            description="",
            pubdate=episode.pubdate,
            content="",
        )
    feeds_dir.mkdir(parents=True, exist_ok=True)
    with (feeds_dir / f"{feed_id}.xml").open("w", encoding="utf-8") as fp:
        feed.write(fp, "utf-8")


def build_feed(fetch: Callable[[str], str | None], feed_id: str, feeds_dir: Path) -> str | None:
    html = fetch(comic_url(feed_id))
    if html is None:
        logger.warning("failed to retrieve %s", feed_id)
        return None
    comic = parse_comic(html)
    if comic is None:
        # WAF のチャレンジ頁がそのまま返ったときもここに来る。頭を残して原因を追えるようにする
        logger.warning("unexpected page for %s: %r", feed_id, html[:400])
        return None
    write_feed(feed_id, comic, feeds_dir)
    logger.info("%s %s (%d free episodes)", feed_id, comic.title, len(comic.episodes))
    return comic.title


def main(
    *,
    feed_list: Path = FEED_LIST_PATH,
    feeds_dir: Path = FEEDS_DIR,
    open_fetcher: Callable[
        [], AbstractContextManager[Callable[[str], str | None]]
    ] = browser_fetcher,
) -> None:
    feed_ids = read_feed_ids(feed_list, FEED_ID_RE)
    fetched: dict[str, str] = {}
    with open_fetcher() as fetch:
        for feed_id in feed_ids:
            try:
                title = build_feed(fetch, feed_id, feeds_dir)
            except Exception:
                # 1 作品のブラウザ操作の失敗で、残りの作品の更新まで止めない
                logger.exception("failed to build feed for %s", feed_id)
                continue
            if title is not None:
                fetched[feed_id] = title
    logger.info("fetched %d/%d comics", len(fetched), len(feed_ids))

    entries = resolve_index_entries(feed_ids, fetched, feeds_dir)
    render_index(entries, feeds_dir=feeds_dir, template_dir=TEMPLATE_DIR)
