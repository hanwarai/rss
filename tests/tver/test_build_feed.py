from pathlib import Path

import pytest
import requests
import requests_mock as rm_module

from rsskit import create_session
from sites.tver.scraper import Platform, build_series_feed, create_platform

from .api import PLATFORM_TOKEN, PLATFORM_UID, episode, register_platform, register_series

SERIES = "sr9veqmphf"
PLATFORM = Platform(uid=PLATFORM_UID, token=PLATFORM_TOKEN)


def build(feeds_dir: Path) -> str:
    return build_series_feed(create_session(), SERIES, PLATFORM, feeds_dir)


def read_feed(feeds_dir: Path) -> str:
    return (feeds_dir / f"{SERIES}.xml").read_text(encoding="utf-8")


def test_creates_platform_from_api(requests_mock: rm_module.Mocker) -> None:
    register_platform(requests_mock)
    assert create_platform(create_session()) == PLATFORM


def test_collects_episodes_across_seasons(requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
    register_series(
        requests_mock,
        SERIES,
        "ゴリパラ見聞録",
        {
            "ss1": [("ep1", episode("ep1", title="長崎編", label="12月1日(月)放送分"))],
            "ss2": [("ep2", episode("ep2", title="佐賀編"))],
        },
    )

    assert build(tmp_path) == "ゴリパラ見聞録"

    xml = read_feed(tmp_path)
    assert "<title>長崎編: 12月1日(月)放送分</title>" in xml
    assert "佐賀編" in xml
    assert 'href="https://tver.jp/episodes/ep1"' in xml
    # viewStatus.startAt (epoch 秒) が配信開始日時
    assert "2025-12-01T00:00:00" in xml


def test_skips_contents_that_are_not_episodes(
    requests_mock: rm_module.Mocker, tmp_path: Path
) -> None:
    register_series(
        requests_mock, SERIES, "作品", {"ss1": [("live1", None), ("ep1", episode("ep1"))]}
    )

    build(tmp_path)

    xml = read_feed(tmp_path)
    assert "ep1" in xml
    assert "live1" not in xml


def test_keeps_seeded_feed_when_an_episode_fails(
    requests_mock: rm_module.Mocker, tmp_path: Path
) -> None:
    # 途中で落ちたら書きかけのフィードで seed を上書きしない
    seeded = tmp_path / f"{SERIES}.xml"
    seeded.write_text("seeded", encoding="utf-8")
    register_series(
        requests_mock, SERIES, "作品", {"ss1": [("ep1", episode("ep1")), ("ep2", episode("ep2"))]}
    )
    requests_mock.get("https://statics.tver.jp/content/episode/ep2.json", status_code=500)

    with pytest.raises(requests.HTTPError):
        build(tmp_path)
    assert seeded.read_text(encoding="utf-8") == "seeded"
