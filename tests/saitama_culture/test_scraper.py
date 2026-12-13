from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import requests
import requests_mock as rm_module

from sites.saitama_culture import scraper

DETAIL = "https://p-ticket.jp/saitama-culture/show/bc260501/schedule"
IMAGE = "https://cdn.p-ticket.jp/saitama-culture/event/bc260501/internet_pic0_image"


@pytest.fixture
def show_full() -> dict[str, Any]:
    return {
        "show_group_id": "bc260501",
        "show_group_main_title": "第3回トランペット音楽の魅力",
        "show_group_sub_title": "トランペット音楽の魅力",
        "show_term": "2026/5/1(金) 18:30",
        "disp_sort": "202605011830",
        "genre_nm": "音楽",
        "sub_genre_nm": "クラシック",
        "hall_nm": "さいたま市文化センター",
        "sales_list": [{"sales_term": "2026/3/13(金) 10:00", "show_sales_status": "空席あり"}],
    }


def mock_api(requests_mock: rm_module.Mocker, payload: object, status_code: int = 200) -> None:
    requests_mock.get(scraper.API_URL, json=payload, status_code=status_code)


def test_parse_disp_sort_reads_jst_minutes() -> None:
    assert scraper.parse_disp_sort("202605011830") == datetime(2026, 5, 1, 9, 30, tzinfo=UTC)


def test_parse_disp_sort_rejects_bad_format() -> None:
    with pytest.raises(ValueError, match="does not match"):
        scraper.parse_disp_sort("not-a-date")


@pytest.mark.parametrize(
    ("show", "expected"),
    [
        ({"show_group_main_title": "メイン", "show_group_sub_title": "サブ"}, "メイン - サブ"),
        ({"show_group_main_title": "同じ", "show_group_sub_title": "同じ"}, "同じ"),
        ({"show_group_id": "bc1"}, "bc1"),
    ],
    ids=["main and sub", "sub equals main", "id fallback"],
)
def test_build_title(show: dict[str, Any], expected: str) -> None:
    assert scraper.build_title(show) == expected


def test_build_image_url() -> None:
    assert scraper.build_image_url({"show_group_id": "bc260501"}) == IMAGE
    assert scraper.build_image_url({"show_group_main_title": "no id"}) is None


def test_build_description_lists_meta_only(show_full: dict[str, Any]) -> None:
    desc = scraper.build_description({**show_full, "list_explanation": "長い本文"})

    assert desc.split("<br>") == [
        "公演日時: 2026/5/1(金) 18:30",
        "会場: さいたま市文化センター",
        "ジャンル: 音楽 / クラシック",
        "販売: 空席あり",
    ]


def test_build_description_skips_sales_without_status() -> None:
    desc = scraper.build_description(
        {"sales_list": [{"sales_term": "2026/3/13"}, {"show_sales_status": "完売"}]}
    )
    assert desc == "販売: 完売"


def test_show_to_item_uses_absolute_detail_url_as_id(show_full: dict[str, Any]) -> None:
    item = scraper.show_to_item(show_full)

    # <id> はリーダーがパーマリンクに使う。bare な show_group_id だと相対解決されて 404 になる
    assert item["unique_id"] == DETAIL
    assert item["link"] == DETAIL
    assert item["pubdate"] == datetime(2026, 5, 1, 9, 30, tzinfo=UTC)
    assert item["media_thumbnail"] == IMAGE


def test_build_feed_emits_media_thumbnail_and_skips_broken_shows(
    show_full: dict[str, Any],
) -> None:
    feed = scraper.build_feed([show_full, {"show_group_id": "broken", "disp_sort": "garbage"}])

    xml = feed.writeString("utf-8")
    assert [i["unique_id"] for i in feed.items] == [DETAIL]
    assert 'xmlns:media="http://search.yahoo.com/mrss/"' in xml
    assert f'<media:thumbnail url="{IMAGE}"' in xml
    assert f"<id>{DETAIL}</id>" in xml


def test_fetch_show_list_sends_waf_headers_and_unwraps(
    requests_mock: rm_module.Mocker, show_full: dict[str, Any]
) -> None:
    mock_api(requests_mock, {"status": "success", "data": {"show_list": [show_full]}})

    assert scraper.fetch_show_list(scraper.new_session()) == [show_full]

    request = requests_mock.last_request
    assert request is not None
    # WAF が Origin / Referer を見ていて、無いと 502 が返る
    assert request.headers["Origin"] == "https://p-ticket.jp"
    assert request.headers["Referer"] == "https://p-ticket.jp/saitama-culture"
    assert request.qs == {
        "client_id": ["saitama-culture"],
        "start_position": ["1"],
        "end_position": ["100"],
        "member_kb_no": ["0"],
    }


@pytest.mark.parametrize(
    ("payload", "status_code", "error"),
    [
        ({"status": "fail", "data": {}}, 200, RuntimeError),
        ({"status": "success", "data": {"show_list": "oops"}}, 200, RuntimeError),
        ({"status": "success"}, 502, requests.HTTPError),
    ],
    ids=["fail status", "non-list show_list", "http error"],
)
def test_fetch_show_list_rejects_unexpected_responses(
    requests_mock: rm_module.Mocker, payload: object, status_code: int, error: type[Exception]
) -> None:
    mock_api(requests_mock, payload, status_code)

    with pytest.raises(error):
        scraper.fetch_show_list(scraper.new_session())


def test_main_writes_feed_xml(
    requests_mock: rm_module.Mocker, tmp_path: Path, show_full: dict[str, Any]
) -> None:
    mock_api(requests_mock, {"status": "success", "data": {"show_list": [show_full]}})
    output = tmp_path / "feeds" / "feed.xml"

    scraper.main(output=output)

    body = output.read_text(encoding="utf-8")
    assert body.startswith("<?xml")
    assert DETAIL in body


@pytest.mark.parametrize(
    "shows",
    [[], [{"show_group_id": "broken", "disp_sort": "garbage"}]],
    ids=["no shows", "every show broken"],
)
def test_main_keeps_previous_feed_when_nothing_is_listed(
    requests_mock: rm_module.Mocker, tmp_path: Path, shows: list[dict[str, Any]]
) -> None:
    # 空のフィードを書くと deploy で公開中の feed.xml が空に上書きされ、購読側の公演が消える
    mock_api(requests_mock, {"status": "success", "data": {"show_list": shows}})
    output = tmp_path / "feeds" / "feed.xml"

    with pytest.raises(RuntimeError, match="0 件"):
        scraper.main(output=output)
    assert not output.exists()
