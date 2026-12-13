import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from sites.alphapolis import scraper

FIXTURES = Path(__file__).parent / "fixtures"
JST = timezone(timedelta(hours=9))


def fixture(feed_id: str) -> str:
    return (FIXTURES / f"{feed_id}.html").read_text(encoding="utf-8")


def page(*, toc: str | None = '{"episodes": []}', banner: str = "") -> str:
    toc_div = (
        f'<div id="app-official-manga-toc"><script type="application/json">{toc}</script></div>'
        if toc is not None
        else ""
    )
    return f'<h1> 作品名 </h1><div class="outline"> あらすじ </div>{banner}{toc_div}'


def test_real_page_keeps_only_free_episodes() -> None:
    # 895000315『勘違いの工房主』の実ページ。74 話中 30 話が無料
    comic = scraper.parse_comic(fixture("895000315"))

    assert comic is not None
    assert comic.title == "勘違いの工房主"
    assert comic.description.startswith("ある日突然")
    assert comic.image_url is not None
    assert comic.image_url.startswith("https://")
    assert len(comic.episodes) == 30
    assert comic.episodes[0] == scraper.Episode(
        episode_no=3502,
        title="第1回『そんなよくある物語』",
        pubdate=datetime(2019, 12, 17, tzinfo=JST),
        link="https://www.alphapolis.co.jp/manga/official/895000315/3502",
    )


def test_another_real_page() -> None:
    comic = scraper.parse_comic(fixture("48000051"))

    assert comic is not None
    assert comic.title == "月が導く異世界道中"
    assert len(comic.episodes) == 15


def test_waf_challenge_page_is_rejected() -> None:
    html = "<html><script>window.awsWafCookieDomainList = [];</script></html>"
    assert scraper.parse_comic(html) is None


@pytest.mark.parametrize("html", [page()[: page().index("<div")], page().replace("<h1>", "<h2>")])
def test_page_without_outline_or_title_is_rejected(html: str) -> None:
    assert scraper.parse_comic(html) is None


def test_trims_title_and_outline_and_tolerates_missing_banner() -> None:
    comic = scraper.parse_comic(page())

    assert comic == scraper.Comic(
        title="作品名", description="あらすじ", image_url=None, episodes=[]
    )


def test_reads_banner_image() -> None:
    comic = scraper.parse_comic(page(banner='<div class="manga-bigbanner"><img src="b.jpg"></div>'))

    assert comic is not None
    assert comic.image_url == "b.jpg"


@pytest.mark.parametrize(
    "toc", [None, "{not json", ""], ids=["no toc", "broken json", "empty script"]
)
def test_unreadable_episode_list_yields_no_episodes(toc: str | None) -> None:
    comic = scraper.parse_comic(page(toc=toc))

    assert comic is not None
    assert comic.episodes == []


def raw_episode(**overrides: Any) -> dict[str, Any]:  # noqa: ANN401
    raw: dict[str, Any] = {
        "episodeNo": 7,
        "mainTitle": "第7回",
        "shortTitle": "7",
        "upTime": "2026.4.5 更新",
        "url": "/manga/official/1/7",
        "rental": {"isFree": True},
    }
    raw.update(overrides)
    return raw


def test_parse_episode() -> None:
    assert scraper.parse_episode(raw_episode()) == scraper.Episode(
        episode_no=7,
        title="第7回",
        pubdate=datetime(2026, 4, 5, tzinfo=JST),
        link="https://www.alphapolis.co.jp/manga/official/1/7",
    )


def test_parse_episode_falls_back_to_short_title() -> None:
    episode = scraper.parse_episode(raw_episode(mainTitle=""))

    assert episode is not None
    assert episode.title == "7"


@pytest.mark.parametrize(
    "overrides",
    [
        {"rental": {"isFree": False}},
        {"rental": None},
        {"episodeNo": None},
        {"mainTitle": None, "shortTitle": None},
        {"url": None},
        {"upTime": None},
        {"upTime": "2026.2.30"},
    ],
    ids=["paid", "no rental", "no number", "no title", "no url", "no date", "impossible date"],
)
def test_parse_episode_rejects_paid_or_broken(overrides: dict[str, Any]) -> None:
    assert scraper.parse_episode(raw_episode(**overrides)) is None


def test_episode_list_keeps_page_order_and_drops_paid() -> None:
    episodes = [
        raw_episode(episodeNo=1, url="/a/1"),
        raw_episode(episodeNo=2, rental={"isFree": False}),
        raw_episode(episodeNo=3, url="/a/3"),
    ]
    comic = scraper.parse_comic(page(toc=json.dumps({"episodes": episodes})))

    assert comic is not None
    assert [e.episode_no for e in comic.episodes] == [1, 3]
