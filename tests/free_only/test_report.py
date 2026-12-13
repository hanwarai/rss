"""件数サマリと警告。

scrape() は例外しか握らないので「selector が外れて 0 件」は素通りする。
実際コミックガルドはこれで無言のままフィードから欠落していた。ここはその
再発を検知する唯一の経路なので、3 経路 (正常 / 0 件 / 取得失敗) を固定する。
"""

import pytest

from sites.free_only import scraper

DAYS = scraper.Publisher("COMIC DAYS", "https://d.test/series", "https://d.test", lambda _: [])
GARDO = scraper.Publisher("コミックガルド", "https://g.test/series", "https://g.test", lambda _: [])


def test_reports_counts_for_every_publisher(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level("INFO"):
        scraper.report([(DAYS, [scraper.Series("1", "あ")]), (GARDO, [])])
    assert "COMIC DAYS: 1 series" in caplog.text
    assert "コミックガルド: 0 series" in caplog.text


def test_healthy_publisher_produces_no_problem(caplog: pytest.LogCaptureFixture) -> None:
    assert scraper.report([(DAYS, [scraper.Series("1", "あ")])]) == []
    assert not [r for r in caplog.records if r.levelname == "WARNING"]


def test_zero_hits_are_reported_as_a_selector_problem(caplog: pytest.LogCaptureFixture) -> None:
    assert scraper.report([(GARDO, [])]) == ["コミックガルド"]
    assert "コミックガルド: 0 件" in caplog.text


def test_fetch_failure_is_reported_differently_from_zero_hits(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # None は取得失敗。0 件と同じ文言だと selector を無駄に疑うことになる
    assert scraper.report([(GARDO, None)]) == ["コミックガルド"]
    assert "コミックガルド: 取得失敗" in caplog.text


def test_emits_actions_annotation_only_under_ci(capsys: pytest.CaptureFixture[str]) -> None:
    scraper.report([(GARDO, [])], github_actions=True)
    assert "::warning title=コミックガルド::0 件" in capsys.readouterr().out

    scraper.report([(GARDO, [])], github_actions=False)
    assert "::warning" not in capsys.readouterr().out
