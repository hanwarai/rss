"""公開中のフィードと手元の生成物を突き合わせ、公開版から失われたものを退行として出す。

使い方: uv run python tools/diff_published.py sites/<name> https://hanwarai.github.io/<repo>

終了コード:
  0  退行なし。新着は note として出すだけで成否に影響させない
  1  退行あり (公開版にあった feed・entry・index のリンクが生成物に無い、
     または作品名、entry の title・link が変わった)
  2  比較できない (引数の誤り、公開版が 1 つも取れない)

feed.csv を持たない単一フィード型のサイトは、手元の feeds/*.xml を照合対象にする。

生成時刻が違えば新着が増えるのは正常なので、バイト一致では比べない。

移植の検証専用。配信ワークフローの常時ゲートにはしない。無料公開が終わった entry は
正当に消えるので、ゲートにすると作品の無料期間が終わるたびに deploy が止まる。
"""

from __future__ import annotations

import csv
import sys
from dataclasses import dataclass
from html.parser import HTMLParser
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING

from defusedxml import ElementTree

from rsskit import DEFAULT_TIMEOUT, create_session

if TYPE_CHECKING:
    from collections.abc import Sequence

ATOM = "{http://www.w3.org/2005/Atom}"
NOT_GENERATED = "生成されていない"


@dataclass(frozen=True)
class Finding:
    message: str
    regression: bool


@dataclass(frozen=True)
class FeedSummary:
    title: str
    # atom:id -> (entry の title, link の href)
    entries: dict[str, tuple[str, str]]


def _parse_feed(body: bytes) -> FeedSummary | None:
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError:
        return None
    # 件数でなく atom:id で同定する。件数だと 1 件消えて 1 件増えたときに素通りする
    entries: dict[str, tuple[str, str]] = {}
    for entry in root.iter(f"{ATOM}entry"):
        link = entry.find(f"{ATOM}link")
        entries[entry.findtext(f"{ATOM}id") or ""] = (
            entry.findtext(f"{ATOM}title") or "",
            (link.get("href") if link is not None else None) or "",
        )
    return FeedSummary(title=root.findtext(f"{ATOM}title") or "", entries=entries)


def describe_feed(body: bytes) -> str:
    summary = _parse_feed(body)
    if summary is None:
        return "XML として読めない"
    return f"title={summary.title!r}, entry {len(summary.entries)} 件を照合"


def compare_feed(published: bytes, local: bytes | None) -> list[Finding]:
    if local is None:
        return [Finding(NOT_GENERATED, regression=True)]
    before = _parse_feed(published)
    after = _parse_feed(local)
    if after is None:
        return [Finding("生成物を XML として読めない", regression=True)]
    if before is None:
        return [Finding("公開版を XML として読めない", regression=False)]

    findings: list[Finding] = []
    if before.title != after.title:
        findings.append(
            Finding(f"title が変わった: {before.title!r} -> {after.title!r}", regression=True)
        )
    for entry_id, old in before.entries.items():
        new = after.entries.get(entry_id)
        if new is None:
            findings.append(Finding(f"entry が消えた: {entry_id}", regression=True))
        elif new != old:
            findings.append(
                Finding(f"entry が変わった: {entry_id} {old} -> {new}", regression=True)
            )
    findings.extend(
        Finding(f"新着 entry: {entry_id}", regression=False)
        for entry_id in after.entries
        if entry_id not in before.entries
    )
    return findings


class _FeedLinks(HTMLParser):
    # 正規表現で <a> を数えない。index が rss.xml への静的リンクを 1 本持つだけの型だと、
    # 中身が空でも「1 本ある」に見える
    def __init__(self) -> None:
        super().__init__()
        self.feed_ids: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        href = dict(attrs).get("href") or ""
        if tag == "a" and href.endswith(".xml"):
            self.feed_ids.append(href.removesuffix(".xml"))


def _index_feed_ids(body: bytes) -> list[str]:
    parser = _FeedLinks()
    parser.feed(body.decode("utf-8"))
    return parser.feed_ids


def describe_index(body: bytes) -> str:
    return f"リンク {len(_index_feed_ids(body))} 本を照合"


def compare_index(published: bytes, local: bytes | None) -> list[Finding]:
    if local is None:
        return [Finding(NOT_GENERATED, regression=True)]
    before = _index_feed_ids(published)
    after = _index_feed_ids(local)
    findings = [
        Finding(f"index から消えた: {feed_id}", regression=True)
        for feed_id in before
        if feed_id not in after
    ]
    findings.extend(
        Finding(f"index に増えた: {feed_id}", regression=False)
        for feed_id in after
        if feed_id not in before
    )
    return findings


def _read_feed_ids(feed_csv: Path) -> list[str]:
    with feed_csv.open(encoding="utf-8") as fp:
        return [row[0].strip() for row in csv.reader(fp) if row and row[0].strip()]


def _compared_names(site_dir: Path) -> list[str]:
    feed_csv = site_dir / "feed.csv"
    if feed_csv.exists():
        return [f"{feed_id}.xml" for feed_id in _read_feed_ids(feed_csv)] + ["index.html"]
    # feed.csv も index も持たない単一フィード型は、手元の生成物そのものを照合対象にする
    return sorted(path.name for path in (site_dir / "feeds").glob("*.xml"))


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:  # noqa: PLR2004
        print(__doc__, file=sys.stderr)
        return 2
    site_dir, base_url = Path(args[0]), args[1].rstrip("/")
    session = create_session()

    names = _compared_names(site_dir)
    regressions = 0
    published = 0
    for name in names:
        response = session.get(f"{base_url}/{name}", timeout=DEFAULT_TIMEOUT)
        local_path = site_dir / "feeds" / name
        local = local_path.read_bytes() if local_path.exists() else None
        if response.status_code == HTTPStatus.NOT_FOUND:
            print(f"note {name}: 公開版がまだ無い")
            continue
        response.raise_for_status()
        published += 1
        is_index = name == "index.html"
        findings = (compare_index if is_index else compare_feed)(response.content, local)
        for finding in findings:
            print(f"{'REGRESSION' if finding.regression else 'note'} {name}: {finding.message}")
        if not findings:
            # 「差分なし」が何も読めていない結果でないことを、照合した中身で示す
            describe = describe_index if is_index else describe_feed
            print(f"ok {name}: {describe(response.content)}")
        regressions += sum(finding.regression for finding in findings)

    # 公開版が 1 つも取れないなら比較そのものが成り立っていない。URL を打ち間違えると
    # 全件 404 になり、全部 note のまま exit 0 で緑に見える
    if not published:
        print(f"公開版が 1 つも取れない: {base_url}", file=sys.stderr)
        return 2
    print(f"{len(names)} files checked, {regressions} regressions")
    return 1 if regressions else 0


if __name__ == "__main__":
    sys.exit(main())
