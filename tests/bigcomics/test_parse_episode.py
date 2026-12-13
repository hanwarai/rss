from datetime import datetime, timedelta, timezone

import pytest
from bs4 import BeautifulSoup, Tag

from sites.bigcomics import scraper

from .pages import Ep, episode_anchor

TITLE = '<span class="series-eplist-item-h-text">t</span>'
DATE = '<div class="series-eplist-item-meta-date">2026/05/08</div>'
HREF = "/episodes/b23af2d27a7f6"


def anchor_of(html: str) -> Tag:
    anchor = BeautifulSoup(html, "html.parser").find("a")
    assert isinstance(anchor, Tag)
    return anchor


def parse(ep: Ep) -> scraper.Episode | None:
    return scraper.parse_episode(anchor_of(episode_anchor(ep)))


FREE = Ep("b23af2d27a7f6", "第138杯", "2026/05/08")


def test_parses_free_episode() -> None:
    assert parse(FREE) == scraper.Episode(
        episode_hash="b23af2d27a7f6",
        title="第138杯",
        link="https://bigcomics.jp/episodes/b23af2d27a7f6",
        pubdate=datetime(2026, 5, 8, tzinfo=timezone(timedelta(hours=9))),
    )


def test_skips_paid() -> None:
    assert parse(Ep(FREE.hash, FREE.title, FREE.date, paid=True)) is None


def test_skips_waitfree() -> None:
    # 「待つと無料」(eliWfIcon) は今すぐ無料ではないので除外
    assert parse(Ep(FREE.hash, FREE.title, FREE.date, waitfree=True)) is None


@pytest.mark.parametrize(
    ("href", "title", "date"),
    [
        ("/other/abc", TITLE, DATE),
        ("https://example.com/episodes/abc", TITLE, DATE),
        (HREF, "", DATE),
        (HREF, '<span class="series-eplist-item-h-text"> </span>', DATE),
        (HREF, TITLE, ""),
        (HREF, TITLE, '<div class="series-eplist-item-meta-date">not a date</div>'),
    ],
    ids=["other href", "absolute href", "no title", "blank title", "no date", "bad date"],
)
def test_skips_unparseable(href: str, title: str, date: str) -> None:
    assert scraper.parse_episode(anchor_of(f'<a href="{href}">{title}{date}</a>')) is None
