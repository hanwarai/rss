from pathlib import Path

import pytest
import requests
import requests_mock as rm_module

from sites.bigcomics import scraper

from .pages import Ep, series_html

SERIES_A = "5611422227f8d"
SERIES_B = "d65521c8caf23"


@pytest.fixture
def feeds_dir(tmp_path: Path) -> Path:
    return tmp_path / "feeds"


def write_feed_csv(tmp_path: Path, *series_hashes: str) -> Path:
    path = tmp_path / "feed.csv"
    path.write_text("".join(f"{h}\n" for h in series_hashes), encoding="utf-8")
    return path


def seed(feeds_dir: Path, series_hash: str, title: str) -> None:
    feeds_dir.mkdir(parents=True, exist_ok=True)
    (feeds_dir / f"{series_hash}.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>'
        f'<feed xmlns="http://www.w3.org/2005/Atom"><title>{title}</title></feed>',
        encoding="utf-8",
    )


def test_keeps_seeded_title_when_a_series_is_blocked(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    requests_mock.get(scraper.series_url(SERIES_A), status_code=403)
    requests_mock.get(
        scraper.series_url(SERIES_B), text=series_html("作品B", Ep("e1", "第1話", "2026/01/01"))
    )
    seed(feeds_dir, SERIES_A, "作品A")

    fetched = scraper.main(
        feed_list=write_feed_csv(tmp_path, SERIES_A, SERIES_B), feeds_dir=feeds_dir
    )

    # seed で index は埋まるので、今回取れたかどうかは戻り値でしか分からない
    assert fetched == {SERIES_B: "作品B"}
    index = (feeds_dir / "index.html").read_text(encoding="utf-8")
    assert f'<a href="{SERIES_A}.xml">作品A</a>' in index
    assert f'<a href="{SERIES_B}.xml">作品B</a>' in index
    assert index.index("作品A") < index.index("作品B")


def test_connection_failure_on_one_series_does_not_stop_the_others(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    requests_mock.get(scraper.series_url(SERIES_A), exc=requests.ConnectionError("reset"))
    requests_mock.get(scraper.series_url(SERIES_B), text=series_html("作品B"))

    scraper.main(feed_list=write_feed_csv(tmp_path, SERIES_A, SERIES_B), feeds_dir=feeds_dir)

    assert (feeds_dir / f"{SERIES_B}.xml").exists()


def test_fails_without_writing_index_when_every_series_is_blocked(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    # 旧版はここで空の index を書いて exit 0 し、2026-10-23 から 1 か月空を配信した
    requests_mock.get(scraper.series_url(SERIES_A), status_code=403)

    with pytest.raises(ValueError, match="空"):
        scraper.main(feed_list=write_feed_csv(tmp_path, SERIES_A), feeds_dir=feeds_dir)
    assert not (feeds_dir / "index.html").exists()


def test_bundled_feed_csv_has_only_valid_ids() -> None:
    hashes = [
        line.strip()
        for line in scraper.FEED_LIST_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert hashes
    assert all(scraper.SERIES_HASH_RE.fullmatch(h) for h in hashes)
