from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import feedgenerator
from bs4 import BeautifulSoup, Tag

from rsskit import (
    DEFAULT_TIMEOUT,
    create_session,
    read_feed_ids,
    render_index,
    resolve_index_entries,
)

if TYPE_CHECKING:
    import requests

logger = logging.getLogger(__name__)

TITLE_BASE_URL = "https://pocket.shonenmagazine.com/title/"
API_URL = "https://api.pocket.shonenmagazine.com/episode/list"
# 直近の何話を API に問い合わせるか。無料公開は新しい話に付くので、末尾だけで足りる
EPISODE_HASH_WINDOW = 10
# 配信ワークフローの seed は同じ規則で feed.csv の ID を拾う。片方だけ広げないこと
FEED_ID_RE = re.compile(r"[0-9]+")

PACKAGE_DIR = Path(__file__).resolve().parent
FEED_LIST_PATH = PACKAGE_DIR / "feed.csv"
FEEDS_DIR = PACKAGE_DIR / "feeds"
TEMPLATE_DIR = PACKAGE_DIR / "templates"


def title_url(feed_id: str) -> str:
    return f"{TITLE_BASE_URL}{feed_id}"


# x-manga-hash の計算。サイトの JS では mc / vh / Od / wh (= Ae) という難読化名で、
# バンドルと突き合わせるときはその名前で探す
def sha256_hex(data: object) -> str:
    return hashlib.sha256(str(data).encode()).hexdigest()


def sha512_hex(data: object) -> str:
    return hashlib.sha512(str(data).encode()).hexdigest()


def pair_digest(key: object, value: object) -> str:
    return f"{sha256_hex(key)}_{sha512_hex(value)}"


def manga_hash(payload: dict[str, Any]) -> str:
    parts = [pair_digest(key, payload[key]) for key in sorted(payload)]
    return sha512_hex(f"{sha256_hex(','.join(parts))}{pair_digest('', '')}")


def episode_id_list(values: list[Any]) -> list[Any] | None:
    # NUXT_DATA は値を 1 本の配列に平らに並べ、参照をインデックスで持つ
    for value in values:
        if isinstance(value, dict) and "episode_id_list" in value:
            return [values[i] for i in values[value["episode_id_list"]]]
    return None


def new_session() -> requests.Session:
    return create_session(allowed_methods=("GET", "POST"))


def fetch_episode_list(session: requests.Session, episode_ids: list[Any]) -> list[dict[str, Any]]:
    payload = {"episode_id_list": ",".join(map(str, episode_ids[-EPISODE_HASH_WINDOW:]))}
    response = session.post(
        API_URL,
        data=payload,
        timeout=DEFAULT_TIMEOUT,
        headers={
            "Accept": "application/json",
            "Referer": "https://pocket.shonenmagazine.com/",
            "x-manga-hash": manga_hash(payload),
            "x-manga-is-crawler": "false",
            "x-manga-platform": "3",
            "x-manga-client-id": "0",
        },
    )
    response.raise_for_status()
    return list(response.json().get("episode_list", []))


def parse_start_time(text: str) -> datetime:
    # API の start_time は日本時間の壁時計 (エラー応答の server_time も JST)
    return datetime.strptime(f"{text}+0900", "%Y-%m-%d %H:%M:%S%z")


def build_feed_for_title(session: requests.Session, feed_id: str, feeds_dir: Path) -> str | None:
    url = title_url(feed_id)
    response = session.get(url, timeout=DEFAULT_TIMEOUT)
    if not response.ok:
        logger.warning("%s: failed to retrieve (status=%s)", feed_id, response.status_code)
        return None

    soup = BeautifulSoup(response.text, "html.parser")
    script = soup.find("script", id="__NUXT_DATA__")
    h1 = soup.find("h1")
    nuxt_json = script.string if isinstance(script, Tag) else None
    if not nuxt_json or not isinstance(h1, Tag):
        logger.warning("%s: title page structure not recognized", feed_id)
        return None
    episode_ids = episode_id_list(json.loads(nuxt_json))
    if not episode_ids:
        # 空の一覧で API を叩くと空のフィードを書き、seed 済みの話を購読者から消してしまう
        logger.warning("%s: episode_id_list not found in NUXT data", feed_id)
        return None

    title = h1.text.strip()
    description = soup.find("div", class_="p-episode__comic-description")
    cover = soup.select_one("div.p-episode__comic-img img")
    feed = feedgenerator.Atom1Feed(
        title=title,
        link=url,
        description=description.text.strip() if isinstance(description, Tag) else "",
        language="ja",
        image=cover.get("src") if cover is not None else None,
    )
    # API の失敗は握りつぶさない。空のフィードで seed を上書きせず、呼び出し側で作品ごと飛ばす
    for episode in fetch_episode_list(session, episode_ids):
        if episode["point"] != 0:
            continue
        feed.add_item(
            unique_id=episode["episode_id"],
            title=episode["episode_name"],
            link=f"{url}/episode/{episode['episode_id']}",
            description="",
            pubdate=parse_start_time(episode["start_time"]),
            content="",
        )
    logger.info("%s %s (%d free episodes)", feed_id, title, len(feed.items))

    feeds_dir.mkdir(parents=True, exist_ok=True)
    with (feeds_dir / f"{feed_id}.xml").open("w", encoding="utf-8") as fp:
        feed.write(fp, "utf-8")
    return title


def main(*, feed_list: Path = FEED_LIST_PATH, feeds_dir: Path = FEEDS_DIR) -> None:
    session = new_session()
    feed_ids = read_feed_ids(feed_list, FEED_ID_RE)
    fetched: dict[str, str] = {}
    for feed_id in feed_ids:
        try:
            title = build_feed_for_title(session, feed_id, feeds_dir)
        except Exception:
            # 1 作品の通信断やページ構造の変化で、残りの作品の更新まで止めない
            logger.exception("failed to build feed for %s", feed_id)
            continue
        if title is not None:
            fetched[feed_id] = title

    entries = resolve_index_entries(feed_ids, fetched, feeds_dir)
    render_index(entries, feeds_dir=feeds_dir, template_dir=TEMPLATE_DIR)
