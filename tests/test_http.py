import pytest
from requests.adapters import HTTPAdapter

from rsskit.http import DEFAULT_USER_AGENT, create_session


def https_adapter(session: object) -> HTTPAdapter:
    adapter = session.get_adapter("https://example.com")  # type: ignore[attr-defined]
    assert isinstance(adapter, HTTPAdapter)
    return adapter


class TestCreateSession:
    def test_sets_default_user_agent(self) -> None:
        assert create_session().headers["User-Agent"] == DEFAULT_USER_AGENT

    def test_accepts_custom_user_agent(self) -> None:
        assert create_session(user_agent="custom/1.0").headers["User-Agent"] == "custom/1.0"

    def test_merges_extra_headers(self) -> None:
        session = create_session(headers={"x-api-key": "k"})
        assert session.headers["x-api-key"] == "k"
        assert session.headers["User-Agent"] == DEFAULT_USER_AGENT

    def test_does_not_retry_on_403(self) -> None:
        # 上流の WAF が IP を弾いているときにリトライしても通らない。
        # 403 を forcelist に入れると実行時間が 3 倍になるだけ
        adapter = https_adapter(create_session())
        assert 403 not in adapter.max_retries.status_forcelist

    def test_retries_on_transient_statuses(self) -> None:
        adapter = https_adapter(create_session())
        assert {429, 500, 502, 503, 504} <= set(adapter.max_retries.status_forcelist)

    def test_verifies_tls_by_default(self) -> None:
        assert create_session().verify is True

    def test_honours_ssl_verify_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SSL_VERIFY", "False")
        assert create_session().verify is False
