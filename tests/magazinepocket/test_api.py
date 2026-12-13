import pytest
import requests
import requests_mock as rm_module
from requests.adapters import HTTPAdapter

from sites.magazinepocket import scraper


class TestMangaHash:
    # x-manga-hash は 1 bit でも変わると API が弾く。ゴールデン値で固定する
    def test_sha256_hex(self) -> None:
        assert scraper.sha256_hex("hello") == (
            "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"
        )

    def test_sha512_hex(self) -> None:
        assert scraper.sha512_hex("hello") == (
            "9b71d224bd62f3785d96d46ad3ea3d73319bfbc2890caadae2dff72519673ca7"
            "2323c3d99ba5c11d7c7acc6e14b8c5da0c4663475c2e5c3adef46f73bcdec043"
        )

    def test_pair_digest_joins_sha256_and_sha512(self) -> None:
        assert scraper.pair_digest("a", "b") == (
            f"{scraper.sha256_hex('a')}_{scraper.sha512_hex('b')}"
        )

    def test_hash_ignores_key_order(self) -> None:
        a = scraper.manga_hash({"k1": "v1", "k2": "v2"})
        assert a == scraper.manga_hash({"k2": "v2", "k1": "v1"})
        assert a == (
            "9b2ec8e420a774fec72d381688b980e28e4d039cc36da38fcc7edfab339f5f44"
            "24173863eab1902ef23ac03f2385361fc49eb4ace291a1dceb79e19a6fe10811"
        )

    def test_episode_payload_golden(self) -> None:
        assert scraper.manga_hash({"episode_id_list": "1,2,3"}) == (
            "29b12def22e0499d66b654551f3280c202a1354f4a592718869ad69b2b984f52"
            "27adda06e32b273d3808f69e0e1cb558a4b2b7bfd79ec04637437b7c3efefbd9"
        )

    def test_empty_payload_golden(self) -> None:
        assert scraper.manga_hash({}) == (
            "5dfa62945f99778738d39e9e73d7ae2d8963409b6bf67bcd9344fc48cfb36882"
            "f8ce83356488b000f4cb7640eccf8d24084ca7d9f19006d8c44ca62631ac6ad3"
        )


class TestEpisodeIdList:
    def test_follows_nuxt_index_references(self) -> None:
        # NUXT_DATA は値を配列に平らに並べ、参照をインデックスで持つ
        values: list[object] = [{"episode_id_list": 1}, [2, 3, 4], 100, 200, 300]
        assert scraper.episode_id_list(values) == [100, 200, 300]

    def test_finds_key_in_later_dict(self) -> None:
        values: list[object] = [{"something_else": 0}, {"episode_id_list": 2}, [3], 999]
        assert scraper.episode_id_list(values) == [999]

    def test_returns_none_without_key(self) -> None:
        assert scraper.episode_id_list([{"other_key": 1}, "foo", 42]) is None
        assert scraper.episode_id_list([]) is None


class TestFetchEpisodeList:
    def test_posts_with_headers_the_api_requires(self, requests_mock: rm_module.Mocker) -> None:
        requests_mock.post(
            scraper.API_URL,
            request_headers={
                "Referer": "https://pocket.shonenmagazine.com/",
                "x-manga-is-crawler": "false",
                "x-manga-platform": "3",
                # 無いと 400 (response_code 1001) が返る。2026-12-13 に実 API で確認
                "x-manga-client-id": "0",
                "x-manga-hash": scraper.manga_hash({"episode_id_list": "1,2,3"}),
            },
            json={"episode_list": [{"episode_id": 1}]},
        )
        assert scraper.fetch_episode_list(scraper.new_session(), [1, 2, 3]) == [{"episode_id": 1}]

    def test_sends_only_last_window_of_ids(self, requests_mock: rm_module.Mocker) -> None:
        requests_mock.post(scraper.API_URL, json={"episode_list": []})
        ids = list(range(100, 100 + scraper.EPISODE_HASH_WINDOW + 3))

        scraper.fetch_episode_list(scraper.new_session(), ids)

        request = requests_mock.last_request
        assert request is not None
        tail = ",".join(str(i) for i in ids[-scraper.EPISODE_HASH_WINDOW :])
        assert request.text == f"episode_id_list={tail.replace(',', '%2C')}"

    def test_missing_key_is_empty(self, requests_mock: rm_module.Mocker) -> None:
        requests_mock.post(scraper.API_URL, json={"other": "data"})
        assert scraper.fetch_episode_list(scraper.new_session(), [1]) == []

    def test_raises_on_http_error(self, requests_mock: rm_module.Mocker) -> None:
        requests_mock.post(scraper.API_URL, status_code=500)
        with pytest.raises(requests.HTTPError):
            scraper.fetch_episode_list(scraper.new_session(), [1])

    def test_session_retries_the_episode_post(self) -> None:
        adapter = scraper.new_session().get_adapter("https://api.pocket.shonenmagazine.com/")
        assert isinstance(adapter, HTTPAdapter)
        methods = adapter.max_retries.allowed_methods
        assert methods is not None
        assert "POST" in methods
