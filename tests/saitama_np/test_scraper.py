import io
from datetime import UTC, datetime
from pathlib import Path

import pytest
import requests_mock as rm_module
from bs4 import BeautifulSoup, Tag

from rsskit import create_session
from sites.saitama_np import scraper


def make_li(html: str) -> Tag:
    li = BeautifulSoup(html, "lxml").find("li")
    assert isinstance(li, Tag)
    return li


def article_li(article_id: str, title: str, date: str = "2026/05/14", picture: str = "") -> str:
    url = f"https://www.saitama-np.co.jp/articles/{article_id}"
    picbox = f'<div class="newslist-1-picbox"><img src="{picture}"></div>' if picture else ""
    return (
        f'<li><h2 class="newslist-1-tt"><a href="{url}">{title}</a></h2>'
        f'<div class="newslist-1-date newsdate">{date}</div>{picbox}</li>'
    )


def list_page(*items: str, sp_items: str = "") -> str:
    # サイトは pc-only / sp-only の二重実装で、同じ記事が 2 セット並ぶ
    return (
        "<html><body>"
        f'<div class="pc-only"><ul class="newslist-1-grid">{"".join(items)}</ul></div>'
        f'<div class="sp-only"><ul class="newslist-1-grid">{sp_items}</ul></div>'
        "</body></html>"
    )


SAMPLE = list_page(
    article_li("196026", "記事タイトル A", picture="https://www.saitama-np.co.jp/upload/A.jpg"),
    article_li("195384", "記事タイトル B", "2026/05/10"),
    sp_items=article_li("196026", "記事タイトル A (sp)"),
)


def ids(items: list[dict[str, object]]) -> list[str]:
    return [scraper.extract_article_id(str(item["unique_id"])) for item in items]


class TestParse:
    def test_date_is_japan_midnight_in_utc(self) -> None:
        assert scraper.parse_date("2026/05/14") == datetime(2026, 5, 13, 15, 0, tzinfo=UTC)

    def test_rejects_bad_date(self) -> None:
        with pytest.raises(ValueError, match="invalid date format"):
            scraper.parse_date("not-a-date")

    def test_rejects_non_article_link(self) -> None:
        with pytest.raises(ValueError, match="no article id"):
            scraper.extract_article_id("https://www.saitama-np.co.jp/about")

    def test_item_uses_absolute_url_as_id(self) -> None:
        # bare な記事 ID だと、リーダーがフィード URL に相対解決して 404 のパーマリンクになる
        item = scraper.parse_item(make_li(article_li("123", "タイトル", picture="https://x/t.jpg")))
        assert item["unique_id"] == "https://www.saitama-np.co.jp/articles/123"
        assert item["link"] == "https://www.saitama-np.co.jp/articles/123"
        assert item["title"] == "タイトル"
        assert item["media_thumbnail"] == "https://x/t.jpg"

    def test_item_without_picture_has_no_thumbnail(self) -> None:
        assert "media_thumbnail" not in scraper.parse_item(make_li(article_li("1", "タイトル")))

    @pytest.mark.parametrize(
        ("html", "message"),
        [
            ('<li><div class="newslist-1-date">2026/05/14</div></li>', "missing title"),
            (
                (
                    '<li><h2 class="newslist-1-tt"><a href="https://www.saitama-np.co.jp/articles/1">'
                    '</a></h2><div class="newslist-1-date">2026/05/14</div></li>'
                ),
                "empty title",
            ),
            (
                (
                    '<li><h2 class="newslist-1-tt"><a>タイトル</a></h2>'
                    '<div class="newslist-1-date">2026/05/14</div></li>'
                ),
                "missing href",
            ),
            (
                (
                    '<li><h2 class="newslist-1-tt">'
                    '<a href="https://www.saitama-np.co.jp/articles/1">タイトル</a></h2></li>'
                ),
                "missing date",
            ),
        ],
    )
    def test_item_rejects_broken_markup(self, html: str, message: str) -> None:
        with pytest.raises(ValueError, match=message):
            scraper.parse_item(make_li(html))

    def test_items_ignore_sp_only_duplicates(self) -> None:
        assert ids(scraper.parse_items(SAMPLE)) == ["196026", "195384"]

    def test_items_silently_drop_ad_slots(self, caplog: pytest.LogCaptureFixture) -> None:
        # 広告枠の li は h2.newslist-1-tt を持たない。記事ではないので警告も出さない
        ad = '<li><div data-cptid="1539112"><script>/* ad */</script></div></li>'
        with caplog.at_level("WARNING"):
            items = scraper.parse_items(list_page(article_li("1", "A"), ad, article_li("2", "B")))
        assert ids(items) == ["1", "2"]
        assert not caplog.records

    def test_items_skip_links_that_are_not_articles(self) -> None:
        special = (
            '<li><h2 class="newslist-1-tt"><a href="https://www.saitama-np.co.jp/special/x">'
            '特集</a></h2><div class="newslist-1-date">2026/05/14</div></li>'
        )
        assert ids(scraper.parse_items(list_page(special, article_li("1", "OK")))) == ["1"]

    def test_items_skip_broken_articles(self, caplog: pytest.LogCaptureFixture) -> None:
        broken = (
            '<li><h2 class="newslist-1-tt">'
            '<a href="https://www.saitama-np.co.jp/articles/2">NG</a></h2></li>'
        )
        with caplog.at_level("WARNING"):
            items = scraper.parse_items(list_page(article_li("1", "OK"), broken))
        assert ids(items) == ["1"]
        assert "skipping list item" in caplog.text


class TestFeed:
    def render(self, items: list[dict[str, object]]) -> str:
        buf = io.StringIO()
        scraper.build_feed(items).write(buf, "utf-8")
        return buf.getvalue()

    def test_emits_media_thumbnail_with_namespace(self) -> None:
        xml = self.render(scraper.parse_items(SAMPLE))
        assert 'xmlns:media="http://search.yahoo.com/mrss/"' in xml
        assert '<media:thumbnail url="https://www.saitama-np.co.jp/upload/A.jpg"' in xml
        assert "<id>https://www.saitama-np.co.jp/articles/196026</id>" in xml
        assert "記事タイトル B" in xml

    def test_omits_thumbnail_when_absent(self) -> None:
        xml = self.render(scraper.parse_items(list_page(article_li("1", "A"))))
        assert "<media:thumbnail" not in xml


class TestFetch:
    def test_identifies_itself_with_user_agent(self, requests_mock: rm_module.Mocker) -> None:
        requests_mock.get(
            scraper.SOURCE_URL,
            request_headers={"User-Agent": scraper.USER_AGENT},
            text="<html></html>",
        )
        assert scraper.fetch_html(scraper.new_session()) == "<html></html>"

    def test_detects_charset_missing_from_header(self, requests_mock: rm_module.Mocker) -> None:
        # Content-Type に charset が無いと requests は ISO-8859-1 で読み、日本語が化ける
        body = list_page(article_li("1", "さいたま市で秋祭り、にぎわう")).encode()
        requests_mock.get(scraper.SOURCE_URL, content=body, headers={"Content-Type": "text/html"})
        assert "さいたま市で秋祭り" in scraper.fetch_html(create_session())


class TestMain:
    def test_writes_feed(self, requests_mock: rm_module.Mocker, tmp_path: Path) -> None:
        requests_mock.get(scraper.SOURCE_URL, text=SAMPLE)
        output = tmp_path / "feeds" / "feed.xml"

        scraper.main(output=output)

        body = output.read_text(encoding="utf-8")
        assert body.startswith("<?xml")
        assert "196026" in body
        assert "195384" in body

    def test_fails_without_writing_when_no_articles(
        self, requests_mock: rm_module.Mocker, tmp_path: Path
    ) -> None:
        # セレクタが上流の HTML 変更で外れると 0 件になる。空フィードで既存を潰さない
        requests_mock.get(scraper.SOURCE_URL, text="<html><body></body></html>")
        output = tmp_path / "feeds" / "feed.xml"

        with pytest.raises(RuntimeError, match="0 件"):
            scraper.main(output=output)
        assert not output.exists()
