from __future__ import annotations

import os
from typing import TYPE_CHECKING

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

if TYPE_CHECKING:
    from collections.abc import Mapping

# 各サイトの main.py に散っていた Chrome の UA。1 か所で bump できるようにまとめた
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)

DEFAULT_TIMEOUT = (5, 30)


def create_session(
    *,
    user_agent: str | None = DEFAULT_USER_AGENT,
    headers: Mapping[str, str] | None = None,
    allowed_methods: tuple[str, ...] = ("GET",),
    total_retries: int = 2,
    backoff_factor: float = 0.5,
) -> requests.Session:
    session = requests.Session()
    # 403 は status_forcelist に入れない。上流の WAF が IP で弾いているときに
    # リトライしても通らず、実行時間だけが伸びる (bigcomics.jp で実測)
    retry = Retry(
        total=total_retries,
        backoff_factor=backoff_factor,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=allowed_methods,
    )
    session.mount("https://", HTTPAdapter(max_retries=retry))
    if user_agent is not None:
        session.headers["User-Agent"] = user_agent
    if headers:
        session.headers.update(headers)
    # SSL_VERIFY=False は社内プロキシ下でのローカル実行専用。CI では設定しない
    session.verify = os.getenv("SSL_VERIFY", "True") == "True"
    return session
