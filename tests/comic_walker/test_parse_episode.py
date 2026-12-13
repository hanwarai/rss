from datetime import UTC, datetime

from sites.comic_walker.scraper import parse_episode

from .pages import episode

WORK_CODE = "KC_003921_S"


def test_drops_episode_outside_free_period() -> None:
    assert parse_episode(WORK_CODE, episode(isActive=False)) is None


def test_drops_promotion() -> None:
    assert parse_episode(WORK_CODE, episode(type="pr")) is None


def test_drops_episode_missing_required_fields() -> None:
    assert parse_episode(WORK_CODE, episode(code=None)) is None
    assert parse_episode(WORK_CODE, episode(title="")) is None
    assert parse_episode(WORK_CODE, episode(updateDate=None)) is None


def test_drops_episode_with_unparsable_date() -> None:
    assert parse_episode(WORK_CODE, episode(updateDate="not a date")) is None


def test_parses_active_free_episode() -> None:
    parsed = parse_episode(WORK_CODE, episode())
    assert parsed is not None
    assert parsed.unique_id == "KC_0039210000100011_E"
    assert parsed.title == "第1話"
    assert parsed.link == (
        "https://comic-walker.com/detail/KC_003921_S/episodes/"
        "KC_0039210000100011_E?episodeType=first"
    )
    assert parsed.pubdate == datetime(2022, 4, 27, 2, 0, 0, tzinfo=UTC)


def test_blank_subtitle_leaves_no_trailing_space() -> None:
    parsed = parse_episode(WORK_CODE, episode(subTitle=" "))
    assert parsed is not None
    assert parsed.title == "第1話"


def test_appends_subtitle_when_present() -> None:
    parsed = parse_episode(WORK_CODE, episode(subTitle="序章"))
    assert parsed is not None
    assert parsed.title == "第1話 序章"
