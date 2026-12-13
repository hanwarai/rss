from datetime import UTC, datetime
from pathlib import Path

import feedgenerator
import pytest
import requests_mock as rm_module

from tools.diff_published import Finding, compare_feed, compare_index, main

BASE = "https://example.github.io/site-rss"


def atom(title: str, *entry_ids: str) -> bytes:
    entries = "".join(
        f"<entry><title>話 {entry_id}</title><id>{entry_id}</id></entry>" for entry_id in entry_ids
    )
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<feed xmlns="http://www.w3.org/2005/Atom" xml:lang="ja"><title>{title}</title>'
        f"{entries}</feed>"
    ).encode()


def index(*feed_ids: str, extra: str = "") -> bytes:
    links = "".join(f'<li><a href="{feed_id}.xml">{feed_id}</a></li>' for feed_id in feed_ids)
    return f"<html><body>{extra}<ul>{links}</ul></body></html>".encode()


def generated(title: str, *episodes: tuple[str, str]) -> bytes:
    # 合成 XML だけで検証すると、実際の feedgenerator の出力を読めていなくても通る
    feed = feedgenerator.Atom1Feed(
        title=title, link="https://example.com/", description="", language="ja"
    )
    for unique_id, episode_title in episodes:
        feed.add_item(
            unique_id=unique_id,
            title=episode_title,
            link=f"https://example.com/{unique_id}",
            description="",
            pubdate=datetime(2026, 1, 1, tzinfo=UTC),
            content="",
        )
    return str(feed.writeString("utf-8")).encode()


def regressions(findings: list[Finding]) -> list[str]:
    return [f.message for f in findings if f.regression]


class TestCompareFeed:
    def test_identical_feed_has_no_findings(self) -> None:
        feed = atom("作品", "E1", "E2")
        assert compare_feed(feed, feed) == []

    def test_missing_local_feed_is_regression(self) -> None:
        assert regressions(compare_feed(atom("作品", "E1"), None)) == ["生成されていない"]

    def test_lost_entry_is_regression_even_if_count_is_unchanged(self) -> None:
        # 件数比較だと「1 件消えて 1 件増えた」が素通りする
        findings = compare_feed(atom("作品", "E1", "E2"), atom("作品", "E1", "E3"))
        assert regressions(findings) == ["entry が消えた: E2"]
        assert [f.message for f in findings if not f.regression] == ["新着 entry: E3"]

    def test_changed_title_is_regression(self) -> None:
        findings = compare_feed(atom("作品", "E1"), atom("別の作品", "E1"))
        assert regressions(findings) == ["title が変わった: '作品' -> '別の作品'"]

    def test_only_new_entries_are_not_regression(self) -> None:
        findings = compare_feed(atom("作品", "E1"), atom("作品", "E1", "E2"))
        assert regressions(findings) == []
        assert findings

    def test_reads_feedgenerator_output(self) -> None:
        before = generated("作品", ("E1", "第1話"), ("E2", "第2話"))
        after = generated("作品", ("E1", "第1話"))
        assert compare_feed(before, before) == []
        assert regressions(compare_feed(before, after)) == ["entry が消えた: E2"]

    def test_changed_entry_title_is_regression(self) -> None:
        before = generated("作品", ("E1", "第1話 序章"))
        after = generated("作品", ("E1", "第1話"))
        expected = (
            "entry が変わった: E1 ('第1話 序章', 'https://example.com/E1')"
            " -> ('第1話', 'https://example.com/E1')"
        )
        assert regressions(compare_feed(before, after)) == [expected]

    def test_unparsable_local_feed_is_regression(self) -> None:
        findings = compare_feed(atom("作品", "E1"), b"<feed><unclosed>")
        assert regressions(findings) == ["生成物を XML として読めない"]


class TestCompareIndex:
    def test_lost_link_is_regression(self) -> None:
        findings = compare_index(index("A", "B"), index("A"))
        assert regressions(findings) == ["index から消えた: B"]

    def test_swapped_link_is_regression_even_if_count_is_unchanged(self) -> None:
        findings = compare_index(index("A", "B"), index("A", "C"))
        assert regressions(findings) == ["index から消えた: B"]

    def test_only_static_link_does_not_hide_empty_index(self) -> None:
        # 正規表現で <a> を数えると、静的リンク 1 本の空 index が「1 本ある」に見える
        static = '<a href="rss.xml">rss</a>'
        findings = compare_index(index("A", extra=static), index(extra=static))
        assert regressions(findings) == ["index から消えた: A"]

    def test_missing_local_index_is_regression(self) -> None:
        assert regressions(compare_index(index("A"), None)) == ["生成されていない"]


class TestMain:
    @pytest.fixture
    def site_dir(self, tmp_path: Path) -> Path:
        (tmp_path / "feed.csv").write_text("A\nB\n", encoding="utf-8")
        feeds = tmp_path / "feeds"
        feeds.mkdir()
        (feeds / "A.xml").write_bytes(atom("作品A", "A1", "A2"))
        (feeds / "B.xml").write_bytes(atom("作品B", "B1"))
        (feeds / "index.html").write_bytes(index("A", "B"))
        return tmp_path

    def publish(self, requests_mock: rm_module.Mocker, name: str, body: bytes) -> None:
        requests_mock.get(f"{BASE}/{name}", content=body)

    def test_returns_zero_when_nothing_is_lost(
        self, requests_mock: rm_module.Mocker, site_dir: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.publish(requests_mock, "A.xml", atom("作品A", "A1"))
        self.publish(requests_mock, "B.xml", atom("作品B", "B1"))
        self.publish(requests_mock, "index.html", index("A", "B"))

        assert main([str(site_dir), BASE]) == 0
        # ok の根拠として、公開版から何を読んで照合したかを出す
        out = capsys.readouterr().out
        assert "ok B.xml: title='作品B', entry 1 件を照合" in out
        assert "ok index.html: リンク 2 本を照合" in out

    def test_returns_one_when_published_entry_is_lost(
        self, requests_mock: rm_module.Mocker, site_dir: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.publish(requests_mock, "A.xml", atom("作品A", "A1", "A2"))
        self.publish(requests_mock, "B.xml", atom("作品B", "B0", "B1"))
        self.publish(requests_mock, "index.html", index("A", "B"))

        assert main([str(site_dir), BASE]) == 1
        assert "B.xml: entry が消えた: B0" in capsys.readouterr().out

    def test_returns_two_when_published_index_is_unreachable(
        self, requests_mock: rm_module.Mocker, site_dir: Path
    ) -> None:
        # URL の打ち間違いで全件 404 になると、全部 note のまま緑に見える
        requests_mock.get(rm_module.ANY, status_code=404)

        assert main([str(site_dir), BASE]) == 2

    def test_single_feed_site_compares_local_feed_files(
        self, requests_mock: rm_module.Mocker, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        # feed.csv も index も持たず、feed.xml 1 本だけを配信する型
        (tmp_path / "feeds").mkdir()
        (tmp_path / "feeds" / "feed.xml").write_bytes(atom("まちの話題", "N2"))
        self.publish(requests_mock, "feed.xml", atom("まちの話題", "N1", "N2"))

        assert main([str(tmp_path), BASE]) == 1
        assert "feed.xml: entry が消えた: N1" in capsys.readouterr().out

    def test_single_feed_site_returns_two_when_nothing_is_published(
        self, requests_mock: rm_module.Mocker, tmp_path: Path
    ) -> None:
        (tmp_path / "feeds").mkdir()
        (tmp_path / "feeds" / "feed.xml").write_bytes(atom("まちの話題", "N1"))
        requests_mock.get(rm_module.ANY, status_code=404)

        assert main([str(tmp_path), BASE]) == 2

    def test_unpublished_feed_is_note_not_regression(
        self, requests_mock: rm_module.Mocker, site_dir: Path
    ) -> None:
        # feed.csv に足したばかりの作品は公開版がまだ無い
        self.publish(requests_mock, "A.xml", atom("作品A", "A1"))
        requests_mock.get(f"{BASE}/B.xml", status_code=404)
        self.publish(requests_mock, "index.html", index("A"))

        assert main([str(site_dir), BASE]) == 0
