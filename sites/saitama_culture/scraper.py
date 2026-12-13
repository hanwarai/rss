from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from rsskit import DEFAULT_TIMEOUT, AtomFeedWithMedia, create_session

if TYPE_CHECKING:
    import requests

logger = logging.getLogger(__name__)

API_URL = "https://api.p-ticket.jp/show/get-list-home"
CLIENT_ID = "saitama-culture"
SOURCE_URL = f"https://p-ticket.jp/{CLIENT_ID}"
# 公演詳細は Nuxt の `/:client_id/show/:show_group_id?/schedule` ルート。`/event/...`
# や `/schedule` 抜きは SPA が 404 を描画する (HTTP は 200 なので curl では気付けない)
DETAIL_URL_TEMPLATE = f"{SOURCE_URL}/show/{{show_group_id}}/schedule"
# 画像は CDN 側で、こちらは `/event/` のまま 200 が返る。詳細ページと違うので揃えない
IMAGE_URL_TEMPLATE = (
    f"https://cdn.p-ticket.jp/{CLIENT_ID}/event/{{show_group_id}}/internet_pic0_image"
)

FEED_TITLE = "p-ticket saitama-culture"
FEED_DESCRIPTION = "p-ticket.jp の saitama-culture (さいたま市文化センター等) の公演一覧"

# WAF が Origin/Referer を見ているので、両方付けないと 502 が返る
API_HEADERS = {
    "Origin": "https://p-ticket.jp",
    "Referer": SOURCE_URL,
    "Accept": "application/json, text/plain, */*",
}
RECORD_FETCH_LIMIT = 100

JST = timezone(timedelta(hours=9))

# feed.csv も index も無い単一フィード型。公開 URL は <Pages>/feed.xml
OUTPUT_PATH = Path(__file__).resolve().parent / "feeds" / "feed.xml"


def new_session() -> requests.Session:
    session = create_session()
    session.headers.update(API_HEADERS)
    return session


def fetch_show_list(session: requests.Session) -> list[dict[str, Any]]:
    params: dict[str, str | int] = {
        "client_id": CLIENT_ID,
        "start_position": 1,
        "end_position": RECORD_FETCH_LIMIT,
        "member_kb_no": 0,
    }
    response = session.get(API_URL, params=params, timeout=DEFAULT_TIMEOUT)
    response.raise_for_status()
    payload: dict[str, Any] = response.json()
    if payload.get("status") != "success":
        msg = f"unexpected payload status: {payload!r}"
        raise RuntimeError(msg)
    shows = (payload.get("data") or {}).get("show_list") or []
    if not isinstance(shows, list):
        msg = f"unexpected show_list type: {type(shows).__name__}"
        raise RuntimeError(msg)  # noqa: TRY004
    return shows


def parse_disp_sort(disp_sort: str) -> datetime:
    """`YYYYMMDDHHMM` (日本時間) を UTC の datetime にする。"""
    naive = datetime.strptime(disp_sort, "%Y%m%d%H%M")  # noqa: DTZ007
    return naive.replace(tzinfo=JST).astimezone(UTC)


def build_title(show: dict[str, Any]) -> str:
    main = show.get("show_group_main_title") or show.get("show_group_id") or ""
    sub = show.get("show_group_sub_title")
    if sub and sub != main:
        return f"{main} - {sub}"
    return str(main)


def build_image_url(show: dict[str, Any]) -> str | None:
    show_group_id = show.get("show_group_id")
    if not show_group_id:
        return None
    return IMAGE_URL_TEMPLATE.format(show_group_id=show_group_id)


def build_description(show: dict[str, Any]) -> str:
    # 長文の list_explanation は入れない。一覧で読むには情報が多すぎる
    parts: list[str] = []
    if show.get("show_term"):
        parts.append(f"公演日時: {show['show_term']}")
    if show.get("hall_nm"):
        parts.append(f"会場: {show['hall_nm']}")
    genre = " / ".join(b for b in (show.get("genre_nm"), show.get("sub_genre_nm")) if b)
    if genre:
        parts.append(f"ジャンル: {genre}")
    for sales in show.get("sales_list") or []:
        status = sales.get("show_sales_status")
        if status:
            parts.append(f"販売: {status}")
    return "<br>".join(parts)


def show_to_item(show: dict[str, Any]) -> dict[str, Any]:
    show_group_id = show["show_group_id"]
    link = DETAIL_URL_TEMPLATE.format(show_group_id=show_group_id)
    item: dict[str, Any] = {
        # feedgenerator は unique_id をそのまま Atom の <id> に出す。bare な show_group_id
        # だとリーダーがフィード URL に相対解決し、404 のパーマリンクになる
        "unique_id": link,
        "title": build_title(show),
        "link": link,
        "description": build_description(show),
        "pubdate": parse_disp_sort(show["disp_sort"]),
    }
    image_url = build_image_url(show)
    if image_url is not None:
        item["media_thumbnail"] = image_url
    return item


def build_feed(shows: list[dict[str, Any]]) -> AtomFeedWithMedia:
    feed = AtomFeedWithMedia(
        title=FEED_TITLE, link=SOURCE_URL, description=FEED_DESCRIPTION, language="ja"
    )
    for show in shows:
        try:
            item = show_to_item(show)
        except (KeyError, ValueError) as exc:
            logger.warning("skipping %r: %s", show.get("show_group_id"), exc)
            continue
        feed.add_item(content="", **item)
    return feed


def main(*, output: Path = OUTPUT_PATH) -> None:
    feed = build_feed(fetch_show_list(new_session()))
    # 空のフィードを書くと deploy で公開中の feed.xml が空に上書きされ、購読側の公演が消える
    if not feed.items:
        msg = "公演が 0 件 — API の応答か show_list の形が変わった可能性"
        raise RuntimeError(msg)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as fp:
        feed.write(fp, "utf-8")
    logger.info("wrote %s (%d shows)", output, len(feed.items))
