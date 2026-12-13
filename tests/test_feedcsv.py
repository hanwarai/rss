import re
from pathlib import Path

from rsskit.feedcsv import read_feed_ids, read_feed_rows

WORK_CODE_RE = re.compile(r"KC_\d+_S")


def write_csv(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "feed.csv"
    path.write_text(text, encoding="utf-8")
    return path


class TestReadFeedIds:
    def test_reads_first_column(self, tmp_path: Path) -> None:
        path = write_csv(tmp_path, "KC_000001_S\nKC_000002_S\n")
        assert read_feed_ids(path, WORK_CODE_RE) == ["KC_000001_S", "KC_000002_S"]

    def test_strips_surrounding_whitespace(self, tmp_path: Path) -> None:
        path = write_csv(tmp_path, "  KC_000001_S  \n")
        assert read_feed_ids(path, WORK_CODE_RE) == ["KC_000001_S"]

    def test_skips_blank_lines(self, tmp_path: Path) -> None:
        path = write_csv(tmp_path, "KC_000001_S\n\n\nKC_000002_S\n")
        assert read_feed_ids(path, WORK_CODE_RE) == ["KC_000001_S", "KC_000002_S"]

    def test_skips_ids_failing_the_pattern(self, tmp_path: Path) -> None:
        path = write_csv(tmp_path, "KC_000001_S\n../etc/passwd\nKC_000002_S\n")
        assert read_feed_ids(path, WORK_CODE_RE) == ["KC_000001_S", "KC_000002_S"]

    def test_requires_full_match(self, tmp_path: Path) -> None:
        # fullmatch でないと KC_1_S/../x のようなパスが通り、feeds/ の外に書けてしまう
        path = write_csv(tmp_path, "KC_000001_S/../../x\n")
        assert read_feed_ids(path, WORK_CODE_RE) == []

    def test_removes_duplicates_keeping_first_position(self, tmp_path: Path) -> None:
        path = write_csv(tmp_path, "KC_000002_S\nKC_000001_S\nKC_000002_S\n")
        assert read_feed_ids(path, WORK_CODE_RE) == ["KC_000002_S", "KC_000001_S"]

    def test_ignores_extra_columns(self, tmp_path: Path) -> None:
        path = write_csv(tmp_path, "KC_000001_S,タイトル,memo\n")
        assert read_feed_ids(path, WORK_CODE_RE) == ["KC_000001_S"]


class TestReadFeedRows:
    def test_returns_requested_number_of_columns(self, tmp_path: Path) -> None:
        path = write_csv(tmp_path, "abc,作品名\n")
        assert read_feed_rows(path, 2, re.compile(r"[A-Za-z0-9_-]+")) == [("abc", "作品名")]

    def test_skips_rows_with_too_few_columns(self, tmp_path: Path) -> None:
        path = write_csv(tmp_path, "abc,作品名\nonly-id\n")
        assert read_feed_rows(path, 2, re.compile(r"[A-Za-z0-9_-]+")) == [("abc", "作品名")]

    def test_skips_rows_failing_the_id_pattern(self, tmp_path: Path) -> None:
        path = write_csv(tmp_path, "a b,作品名\nabc,良い\n")
        assert read_feed_rows(path, 2, re.compile(r"[A-Za-z0-9_-]+")) == [("abc", "良い")]
