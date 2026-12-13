from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING

import pytest

from rsskit import read_feed_ids
from sites.alphapolis import scraper

from .test_parse import fixture

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from contextlib import AbstractContextManager
    from pathlib import Path

WAF_PAGE = "<html><script>window.awsWafCookieDomainList = [];</script></html>"


def fake_fetcher(
    pages: dict[str, str | Exception | None],
) -> Callable[[], AbstractContextManager[Callable[[str], str | None]]]:
    @contextmanager
    def open_fetcher() -> Iterator[Callable[[str], str | None]]:
        def fetch(url: str) -> str | None:
            page = pages[url.rsplit("/", 1)[-1]]
            if isinstance(page, Exception):
                raise page
            return page

        yield fetch

    return open_fetcher


def run(tmp_path: Path, feed_ids: list[str], pages: dict[str, str | Exception | None]) -> Path:
    feed_list = tmp_path / "feed.csv"
    feed_list.write_text("".join(f"{feed_id}\n" for feed_id in feed_ids), encoding="utf-8")
    feeds = tmp_path / "feeds"
    scraper.main(feed_list=feed_list, feeds_dir=feeds, open_fetcher=fake_fetcher(pages))
    return feeds


def test_writes_feeds_and_index_in_feed_list_order(tmp_path: Path) -> None:
    feeds = run(
        tmp_path,
        ["48000051", "895000315"],
        {"895000315": fixture("895000315"), "48000051": fixture("48000051")},
    )

    xml = (feeds / "895000315.xml").read_text(encoding="utf-8")
    assert xml.count("<entry>") == 30
    assert "<link" in xml
    assert 'href="https://www.alphapolis.co.jp/manga/official/895000315"' in xml
    assert '<link href="https://www.alphapolis.co.jp/manga/official/895000315/3502"' in xml
    assert "<id>3502</id>" in xml
    html = (feeds / "index.html").read_text(encoding="utf-8")
    assert html.index("48000051.xml") < html.index("895000315.xml")
    assert "https://hanwarai.github.io/alphapolis-rss/895000315.xml" in html


def test_failures_are_skipped_and_logged(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    feeds = run(
        tmp_path,
        ["1", "2", "3", "895000315"],
        {
            "1": None,
            "2": WAF_PAGE,
            "3": RuntimeError("browser crashed"),
            "895000315": fixture("895000315"),
        },
    )

    assert sorted(p.name for p in feeds.glob("*.xml")) == ["895000315.xml"]
    assert "failed to retrieve 1" in caplog.text
    assert "unexpected page for 2" in caplog.text
    assert "awsWafCookieDomainList" in caplog.text
    assert "failed to build feed for 3" in caplog.text


def test_seeded_feed_survives_a_failed_fetch(tmp_path: Path) -> None:
    feeds = run(tmp_path, ["895000315"], {"895000315": fixture("895000315")})
    seeded = (feeds / "895000315.xml").read_text(encoding="utf-8")

    run(
        tmp_path,
        ["48000051", "895000315"],
        {"48000051": fixture("48000051"), "895000315": WAF_PAGE},
    )

    assert '<a href="895000315.xml">勘違いの工房主</a>' in (feeds / "index.html").read_text(
        encoding="utf-8"
    )
    assert (feeds / "895000315.xml").read_text(encoding="utf-8") == seeded


def test_nothing_fetched_and_nothing_seeded_stops_before_index(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="空"):
        run(tmp_path, ["1"], {"1": WAF_PAGE})
    assert not (tmp_path / "feeds" / "index.html").exists()


def test_bundled_feed_list_is_valid() -> None:
    assert read_feed_ids(scraper.FEED_LIST_PATH, scraper.FEED_ID_RE)
