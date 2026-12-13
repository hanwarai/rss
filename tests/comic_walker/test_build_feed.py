from pathlib import Path

import requests_mock as rm_module

from rsskit import create_session
from sites.comic_walker.scraper import build_feed_for_work, detail_url

from .pages import detail_html, episode, next_data_html, work_query

WORK_CODE = "KC_003921_S"
FIXTURES = Path(__file__).parent / "fixtures"


def build(requests_mock: rm_module.Mocker, feeds_dir: Path, html: str) -> str | None:
    requests_mock.get(detail_url(WORK_CODE), text=html)
    return build_feed_for_work(create_session(), WORK_CODE, feeds_dir)


def test_writes_only_episodes_in_free_period(
    requests_mock: rm_module.Mocker, tmp_path: Path
) -> None:
    html = detail_html(
        title="魔術師クノンは見えている",
        episodes=[
            episode("KC_0039210000100011_E", title="第1話"),
            episode("KC_0039210000200011_E", title="第2話", isActive=False),
        ],
    )

    assert build(requests_mock, tmp_path, html) == "魔術師クノンは見えている"

    xml = (tmp_path / f"{WORK_CODE}.xml").read_text(encoding="utf-8")
    assert "第1話" in xml
    assert "第2話" not in xml
    assert (
        "https://comic-walker.com/detail/KC_003921_S/episodes/"
        "KC_0039210000100011_E?episodeType=first"
    ) in xml


def test_puts_newest_episode_first(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    # firstEpisodes は第1話から昇順で来る
    html = detail_html(
        episodes=[
            episode("KC_OLD_E", updateDate="2022-04-27T02:00:00Z"),
            episode("KC_MID_E", updateDate="2023-11-09T02:00:00Z"),
            episode("KC_NEW_E", updateDate="2026-04-27T02:00:00Z"),
        ],
    )

    build(requests_mock, tmp_path, html)

    xml = (tmp_path / f"{WORK_CODE}.xml").read_text(encoding="utf-8")
    assert xml.index("KC_NEW_E") < xml.index("KC_MID_E") < xml.index("KC_OLD_E")


def test_finds_work_query_by_key_not_position(
    requests_mock: rm_module.Mocker, tmp_path: Path
) -> None:
    other = {"queryKey": ["/api/other"], "state": {"data": {"work": {"title": "別物"}}}}
    html = next_data_html([other, work_query(title="本物")])

    assert build(requests_mock, tmp_path, html) == "本物"


def test_returns_none_without_writing_on_http_error(
    requests_mock: rm_module.Mocker, tmp_path: Path
) -> None:
    requests_mock.get(detail_url(WORK_CODE), status_code=404)

    assert build_feed_for_work(create_session(), WORK_CODE, tmp_path) is None
    assert not (tmp_path / f"{WORK_CODE}.xml").exists()


def test_keeps_seeded_feed_on_error_status_with_page_body(
    requests_mock: rm_module.Mocker, tmp_path: Path
) -> None:
    # CDN が古いページを 5xx で返すなど、エラー時でも本文がパースできることがある
    seeded = tmp_path / f"{WORK_CODE}.xml"
    seeded.write_text("seeded", encoding="utf-8")
    requests_mock.get(detail_url(WORK_CODE), status_code=500, text=detail_html(title="エラー本文"))

    assert build_feed_for_work(create_session(), WORK_CODE, tmp_path) is None
    assert seeded.read_text(encoding="utf-8") == "seeded"


def test_returns_none_without_next_data(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    assert build(requests_mock, tmp_path, "<html><body>nope</body></html>") is None


def test_returns_none_on_broken_next_data(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    html = '<script id="__NEXT_DATA__" type="application/json">{broken</script>'
    assert build(requests_mock, tmp_path, html) is None


def test_returns_none_without_work_query(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    assert build(requests_mock, tmp_path, next_data_html([])) is None


def test_returns_none_without_work_title(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    assert build(requests_mock, tmp_path, detail_html(title="")) is None
    assert not (tmp_path / f"{WORK_CODE}.xml").exists()


def test_parses_real_page_snapshot(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    html = (FIXTURES / f"{WORK_CODE}.html").read_text(encoding="utf-8")

    assert build(requests_mock, tmp_path, html) == "魔術師クノンは見えている"

    xml = (tmp_path / f"{WORK_CODE}.xml").read_text(encoding="utf-8")
    # 第1話は恒久無料なので必ず含まれる
    assert "KC_0039210000100011_E" in xml
    assert "第1話" in xml
