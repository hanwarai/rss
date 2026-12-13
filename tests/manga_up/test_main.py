from pathlib import Path

import pytest
import requests
import requests_mock as rm_module

from sites.manga_up import scraper

from .pages import Ch, title_html

TITLE_A = "1069"
TITLE_B = "1032"


@pytest.fixture
def feeds_dir(tmp_path: Path) -> Path:
    return tmp_path / "feeds"


def write_feed_csv(tmp_path: Path, *title_ids: str) -> Path:
    path = tmp_path / "feed.csv"
    path.write_text("".join(f"{t}\n" for t in title_ids), encoding="utf-8")
    return path


def seed(feeds_dir: Path, title_id: str, title: str) -> None:
    feeds_dir.mkdir(parents=True, exist_ok=True)
    (feeds_dir / f"{title_id}.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>'
        f'<feed xmlns="http://www.w3.org/2005/Atom"><title>{title}</title></feed>',
        encoding="utf-8",
    )


def test_keeps_seeded_title_when_a_title_fails(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    requests_mock.get(scraper.title_url(TITLE_A), status_code=403)
    requests_mock.get(scraper.title_url(TITLE_B), text=title_html("作品B", Ch(1, "第1話")))
    seed(feeds_dir, TITLE_A, "作品A")

    fetched = scraper.main(
        feed_list=write_feed_csv(tmp_path, TITLE_A, TITLE_B), feeds_dir=feeds_dir
    )

    assert fetched == {TITLE_B: "作品B"}
    index = (feeds_dir / "index.html").read_text(encoding="utf-8")
    assert f'<a href="{TITLE_A}.xml">作品A</a>' in index
    assert f'<a href="{TITLE_B}.xml">作品B</a>' in index
    assert index.index("作品A") < index.index("作品B")


def test_connection_failure_on_one_title_does_not_stop_the_others(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    requests_mock.get(scraper.title_url(TITLE_A), exc=requests.ConnectionError("reset"))
    requests_mock.get(scraper.title_url(TITLE_B), text=title_html("作品B"))

    scraper.main(feed_list=write_feed_csv(tmp_path, TITLE_A, TITLE_B), feeds_dir=feeds_dir)

    assert (feeds_dir / f"{TITLE_B}.xml").exists()


def test_fails_without_writing_index_when_every_title_fails(
    requests_mock: rm_module.Mocker, tmp_path: Path, feeds_dir: Path
) -> None:
    requests_mock.get(scraper.title_url(TITLE_A), status_code=403)

    with pytest.raises(ValueError, match="空"):
        scraper.main(feed_list=write_feed_csv(tmp_path, TITLE_A), feeds_dir=feeds_dir)
    assert not (feeds_dir / "index.html").exists()


def test_bundled_feed_csv_has_only_valid_ids() -> None:
    ids = scraper.FEED_LIST_PATH.read_text(encoding="utf-8").split()
    assert ids
    assert all(scraper.TITLE_ID_RE.fullmatch(i) for i in ids)
