from pathlib import Path

import pytest

from rsskit.index import (
    IndexEntry,
    read_existing_feed_title,
    render_index,
    resolve_index_entries,
)

ATOM = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>{title}</title></feed>
"""


def write_feed(feeds_dir: Path, feed_id: str, title: str) -> None:
    feeds_dir.mkdir(parents=True, exist_ok=True)
    (feeds_dir / f"{feed_id}.xml").write_text(ATOM.format(title=title), encoding="utf-8")


class TestReadExistingFeedTitle:
    def test_reads_title_from_atom_feed(self, tmp_path: Path) -> None:
        write_feed(tmp_path, "a", "作品A")
        assert read_existing_feed_title(tmp_path, "a") == "作品A"

    def test_returns_none_when_file_absent(self, tmp_path: Path) -> None:
        assert read_existing_feed_title(tmp_path, "missing") is None

    def test_returns_none_on_malformed_xml(self, tmp_path: Path) -> None:
        tmp_path.mkdir(parents=True, exist_ok=True)
        (tmp_path / "broken.xml").write_text("<feed><title>unclosed", encoding="utf-8")
        assert read_existing_feed_title(tmp_path, "broken") is None

    def test_returns_none_when_title_empty(self, tmp_path: Path) -> None:
        write_feed(tmp_path, "empty", "")
        assert read_existing_feed_title(tmp_path, "empty") is None

    def test_ignores_entry_level_title(self, tmp_path: Path) -> None:
        # feed 直下の title だけを見る。entry の title を拾うと最新話名が作品名になる
        (tmp_path / "nested.xml").write_text(
            '<?xml version="1.0" encoding="utf-8"?>'
            '<feed xmlns="http://www.w3.org/2005/Atom">'
            "<title>作品名</title><entry><title>第1話</title></entry></feed>",
            encoding="utf-8",
        )
        assert read_existing_feed_title(tmp_path, "nested") == "作品名"


class TestResolveIndexEntries:
    def test_uses_fetched_title_when_available(self, tmp_path: Path) -> None:
        got = resolve_index_entries(["a"], {"a": "新しいA"}, tmp_path)
        assert got == [IndexEntry(id="a", title="新しいA")]

    def test_falls_back_to_existing_feed_when_fetch_failed(self, tmp_path: Path) -> None:
        write_feed(tmp_path, "b", "既存B")
        got = resolve_index_entries(["a", "b"], {"a": "A"}, tmp_path)
        assert got == [IndexEntry(id="a", title="A"), IndexEntry(id="b", title="既存B")]

    def test_drops_id_with_neither_fetch_nor_existing_feed(self, tmp_path: Path) -> None:
        got = resolve_index_entries(["a", "gone"], {"a": "A"}, tmp_path)
        assert got == [IndexEntry(id="a", title="A")]

    def test_total_fetch_failure_keeps_every_seeded_feed(self, tmp_path: Path) -> None:
        # bigcomics-rss が 2026-10-23 から 1 か月空の index を配信した経路。
        # 上流が全件 403 を返しても、seed 済みのフィードは index に残らなければならない
        for feed_id in ("a", "b", "c"):
            write_feed(tmp_path, feed_id, f"作品{feed_id}")
        got = resolve_index_entries(["a", "b", "c"], {}, tmp_path)
        assert [e.id for e in got] == ["a", "b", "c"]

    def test_preserves_feed_csv_order(self, tmp_path: Path) -> None:
        write_feed(tmp_path, "second", "2")
        got = resolve_index_entries(["first", "second"], {"first": "1"}, tmp_path)
        assert [e.id for e in got] == ["first", "second"]


class TestRenderIndex:
    @pytest.fixture
    def template_dir(self, tmp_path: Path) -> Path:
        d = tmp_path / "templates"
        d.mkdir()
        (d / "index.html").write_text(
            "{% for f in feeds %}<a href='{{ f.id }}.xml'>{{ f.title }}</a>{% endfor %}",
            encoding="utf-8",
        )
        return d

    def test_writes_index_html(self, tmp_path: Path, template_dir: Path) -> None:
        feeds_dir = tmp_path / "feeds"
        render_index(
            [IndexEntry(id="a", title="作品A")],
            feeds_dir=feeds_dir,
            template_dir=template_dir,
        )
        assert "作品A" in (feeds_dir / "index.html").read_text(encoding="utf-8")

    def test_escapes_titles(self, tmp_path: Path, template_dir: Path) -> None:
        feeds_dir = tmp_path / "feeds"
        render_index(
            [IndexEntry(id="a", title="<script>")],
            feeds_dir=feeds_dir,
            template_dir=template_dir,
        )
        assert "<script>" not in (feeds_dir / "index.html").read_text(encoding="utf-8")

    def test_refuses_to_write_empty_index_over_existing_one(
        self, tmp_path: Path, template_dir: Path
    ) -> None:
        # 空の index で上書きすると購読者から全フィードが消える。
        # 取得も seed も全滅したときは前回の index を残して異常終了させる
        feeds_dir = tmp_path / "feeds"
        feeds_dir.mkdir()
        (feeds_dir / "index.html").write_text("<a href='a.xml'>作品A</a>", encoding="utf-8")
        with pytest.raises(ValueError, match="空"):
            render_index([], feeds_dir=feeds_dir, template_dir=template_dir)
        assert "作品A" in (feeds_dir / "index.html").read_text(encoding="utf-8")

    def test_refuses_empty_index_even_when_none_exists(
        self, tmp_path: Path, template_dir: Path
    ) -> None:
        # CI は feeds/ が空の checkout から始まり、seed も index.html は取らない。
        # 上流と seed が同時に全滅したとき、ここで止めないと空の index が deploy される
        feeds_dir = tmp_path / "feeds"
        with pytest.raises(ValueError, match="空"):
            render_index([], feeds_dir=feeds_dir, template_dir=template_dir)
        assert not (feeds_dir / "index.html").exists()
