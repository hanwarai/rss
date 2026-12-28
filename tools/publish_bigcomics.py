"""bigcomics のフィードを生成し、配信リポの feeds/ にコミットして push する。

使い方: uv run python -m tools.publish_bigcomics <hanwarai/bigcomics-rss のチェックアウト>
(ファイル指定で走らせると sites を import できない。-m でリポジトリ直下を import 元にする)

Mac の launchd から tools/bigcomics-routine.sh 経由で呼ぶ。配信リポの Actions は取得をせず、
コミット済みの feeds/ を Pages に出すだけ。1 作品も取れなかったときと、
生成が例外を出したときは push せずに例外で終わる (exit 1)。
"""

from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path
from typing import Protocol

from rsskit import read_feed_ids
from sites.bigcomics import scraper


class Generate(Protocol):
    def __call__(self, *, feed_list: Path, feeds_dir: Path) -> dict[str, str]: ...


def git(repo: Path, *args: str, check: bool = True) -> int:
    return subprocess.run(  # noqa: S603
        ["git", "-C", str(repo), *args],  # noqa: S607
        check=check,
        capture_output=True,
        text=True,
    ).returncode


def publish(
    pages_repo: Path,
    *,
    feed_list: Path = scraper.FEED_LIST_PATH,
    generate: Generate = scraper.main,
) -> str:
    feeds_dir = pages_repo / "feeds"
    ids = read_feed_ids(feed_list, scraper.SERIES_HASH_RE)
    for path in feeds_dir.glob("*.xml"):
        if path.stem not in ids:
            path.unlink()

    fetched = generate(feed_list=feed_list, feeds_dir=feeds_dir)
    summary = f"{len(fetched)}/{len(ids)} 作品を取得"
    # 全作品が取れなくても index は前回のフィードから書けてしまう。ここで止めないと
    # 古いフィードのまま成功に見える (bigcomics は 403 で 1 か月これだった)
    if not fetched:
        msg = f"{summary}。push せずに止めた"
        raise RuntimeError(msg)

    # 配信リポの .gitignore が feeds/*.xml を無視していても載せる
    git(pages_repo, "add", "--all", "--force", "feeds")
    if git(pages_repo, "diff", "--cached", "--quiet", check=False) == 0:
        return f"{summary}、変更なし"
    git(pages_repo, "commit", "-m", f"chore(feeds): bigcomics を更新 ({summary})")
    git(pages_repo, "push", "origin", "HEAD:main")
    return f"{summary}、push した"


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(publish(Path(argv[1])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
