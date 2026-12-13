from pathlib import Path

import pytest
import requests
import requests_mock as rm_module

from sites.tver.scraper import FEED_LIST_PATH, SERIES_ID_RE, main

from .api import PLATFORM_URL, episode, register_platform, register_series

SERIES_A = "sr9veqmphf"
SERIES_B = "srf5mcrw4o"


@pytest.fixture
def feeds_dir(tmp_path: Path) -> Path:
    return tmp_path / "feeds"


def write_feed_csv(tmp_path: Path, *series_ids: str) -> Path:
    path = tmp_path / "feed.csv"
    # 実物の feed.csv は 2 列目に人間向けの番組名を持つ
    path.write_text("".join(f"{sid},メモ\n" for sid in series_ids), encoding="utf-8")
    return path


def seed(feeds_dir: Path, series_id: str, title: str) -> None:
    feeds_dir.mkdir(parents=True, exist_ok=True)
    (feeds_dir / f"{series_id}.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>'
        f'<feed xmlns="http://www.w3.org/2005/Atom"><title>{title}</title></feed>',
        encoding="utf-8",
    )


def read_index(feeds_dir: Path) -> str:
    return (feeds_dir / "index.html").read_text(encoding="utf-8")


def fail_series(m: rm_module.Mocker, series_id: str) -> None:
    m.get(f"https://statics.tver.jp/content/series/{series_id}.json", status_code=500)


def test_keeps_seeded_series_in_index_when_fetch_fails(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    register_platform(requests_mock)
    register_series(requests_mock, SERIES_A, "ゴリパラ見聞録", {"s": [("e1", episode("e1"))]})
    fail_series(requests_mock, SERIES_B)
    seed(feeds_dir, SERIES_B, "水曜日のダウンタウン")

    main(feed_list=write_feed_csv(tmp_path, SERIES_A, SERIES_B), feeds_dir=feeds_dir)

    index = read_index(feeds_dir)
    assert f'<a href="{SERIES_A}.xml">ゴリパラ見聞録</a>' in index
    assert f'<a href="{SERIES_B}.xml">水曜日のダウンタウン</a>' in index


def test_drops_series_with_neither_fetch_nor_seed(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    register_platform(requests_mock)
    register_series(requests_mock, SERIES_A, "ゴリパラ見聞録", {"s": [("e1", episode("e1"))]})
    fail_series(requests_mock, SERIES_B)

    main(feed_list=write_feed_csv(tmp_path, SERIES_A, SERIES_B), feeds_dir=feeds_dir)

    index = read_index(feeds_dir)
    assert f'<a href="{SERIES_A}.xml">' in index
    assert f'<a href="{SERIES_B}.xml">' not in index


def test_keeps_feed_csv_order(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    register_platform(requests_mock)
    register_series(requests_mock, SERIES_A, "あとに書いた方", {"s": []})
    register_series(requests_mock, SERIES_B, "さきに書いた方", {"t": []})

    main(feed_list=write_feed_csv(tmp_path, SERIES_B, SERIES_A), feeds_dir=feeds_dir)

    index = read_index(feeds_dir)
    assert index.index("さきに書いた方") < index.index("あとに書いた方")


def test_fails_without_writing_index_when_nothing_survives(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    register_platform(requests_mock)
    fail_series(requests_mock, SERIES_A)

    with pytest.raises(ValueError, match="空"):
        main(feed_list=write_feed_csv(tmp_path, SERIES_A), feeds_dir=feeds_dir)
    assert not (feeds_dir / "index.html").exists()


def test_fails_without_writing_index_when_platform_is_unavailable(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    # 認証が取れなければどの番組も取れない。index は書かず run を落とす
    requests_mock.post(PLATFORM_URL, status_code=503)

    with pytest.raises(requests.HTTPError):
        main(feed_list=write_feed_csv(tmp_path, SERIES_A), feeds_dir=feeds_dir)
    assert not (feeds_dir / "index.html").exists()


def test_bundled_feed_csv_has_only_valid_series_ids() -> None:
    rows = FEED_LIST_PATH.read_text(encoding="utf-8").splitlines()
    series_ids = [row.split(",")[0].strip() for row in rows if row.strip()]
    assert series_ids
    assert all(SERIES_ID_RE.fullmatch(sid) for sid in series_ids)
