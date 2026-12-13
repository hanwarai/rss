from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from defusedxml import ElementTree
from jinja2 import Environment, FileSystemLoader

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

ATOM_NS = "http://www.w3.org/2005/Atom"

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IndexEntry:
    id: str
    title: str


def read_existing_feed_title(feeds_dir: Path, feed_id: str) -> str | None:
    path = feeds_dir / f"{feed_id}.xml"
    if not path.exists():
        return None
    try:
        root = ElementTree.parse(path).getroot()
    except ElementTree.ParseError:
        logger.warning("could not parse existing feed for %s", feed_id)
        return None
    # find は直下だけを見る。iter だと entry の title を拾って最新話名が作品名になる
    node = root.find(f"{{{ATOM_NS}}}title")
    if node is None or not node.text:
        return None
    return str(node.text)


def resolve_index_entries(
    feed_ids: Sequence[str],
    fetched_titles: Mapping[str, str],
    feeds_dir: Path,
) -> list[IndexEntry]:
    entries: list[IndexEntry] = []
    for feed_id in feed_ids:
        title = fetched_titles.get(feed_id) or read_existing_feed_title(feeds_dir, feed_id)
        if title is None:
            logger.warning("no fetched or existing feed for %s, dropping from index", feed_id)
            continue
        entries.append(IndexEntry(id=feed_id, title=title))
    return entries


def render_index(
    entries: Sequence[IndexEntry],
    *,
    feeds_dir: Path,
    template_dir: Path,
    template_name: str = "index.html",
) -> None:
    target = feeds_dir / "index.html"
    # 取得も seed も全滅したときに空で書き出すと、購読者から全フィードが消える。
    # bigcomics-rss はこの 1 行が無かったため、上流が 403 を返し始めてから 1 か月、
    # run は success のまま空の index を配信し続けた (2026-10-23 〜 11-24)。
    # 既存 index の有無で条件を緩めないこと。CI の feeds/ は毎回空から始まり
    # seed も index.html は取らないので、緩めると CI では一度も発火しない
    if not entries:
        msg = "index が空になる取得結果だったため、書き出さずに中断した"
        raise ValueError(msg)

    env = Environment(loader=FileSystemLoader(str(template_dir)), autoescape=True)
    template = env.get_template(template_name)
    feeds_dir.mkdir(parents=True, exist_ok=True)
    rendered = template.render(feeds=[{"id": e.id, "title": e.title} for e in entries])
    target.write_text(rendered, encoding="utf-8")
