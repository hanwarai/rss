import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from tools import publish_bigcomics

SERIES_A = "5611422227f8d"
SERIES_B = "d65521c8caf23"
GIT = shutil.which("git") or "git"
Generate = Callable[..., dict[str, str]]


def run_git(*args: str) -> str:
    return subprocess.run([GIT, *args], check=True, capture_output=True, text=True).stdout


def git(repo: Path, *args: str) -> str:
    return run_git("-C", str(repo), *args)


@pytest.fixture
def origin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    # 手元の ~/.gitconfig (署名や hook) に左右されないよう、空の設定で走らせる
    (tmp_path / "gitconfig").write_text("", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.com")

    origin = tmp_path / "origin.git"
    seed = tmp_path / "seed"
    run_git("init", "-q", "--bare", "-b", "main", str(origin))
    run_git("init", "-q", "-b", "main", str(seed))
    (seed / "feeds").mkdir()
    (seed / "feeds" / ".gitkeep").write_text("", encoding="utf-8")
    (seed / "feeds" / f"{SERIES_A}.xml").write_text("old A", encoding="utf-8")
    git(seed, "add", ".")
    git(seed, "commit", "-qm", "init")
    git(seed, "push", "-q", str(origin), "HEAD:main")
    return origin


@pytest.fixture
def checkout(tmp_path: Path, origin: Path) -> Path:
    path = tmp_path / "pages"
    run_git("clone", "-q", str(origin), str(path))
    return path


def feed_csv(tmp_path: Path, *ids: str) -> Path:
    path = tmp_path / "feed.csv"
    path.write_text("".join(f"{i}\n" for i in ids), encoding="utf-8")
    return path


def writing(files: dict[str, str], fetched: dict[str, str]) -> Generate:
    def generate(*, feed_list: Path, feeds_dir: Path) -> dict[str, str]:
        assert feed_list.exists()
        for name, text in files.items():
            (feeds_dir / name).write_text(text, encoding="utf-8")
        return fetched

    return generate


def pushed_files(origin: Path) -> dict[str, str]:
    names = git(origin, "ls-tree", "-r", "--name-only", "main", "feeds").split()
    return {Path(n).name: git(origin, "show", f"main:{n}") for n in names}


def test_pushes_generated_feeds(tmp_path: Path, origin: Path, checkout: Path) -> None:
    generate = writing({f"{SERIES_A}.xml": "new A", "index.html": "index"}, {SERIES_A: "A"})

    result = publish_bigcomics.publish(
        checkout, feed_list=feed_csv(tmp_path, SERIES_A), generate=generate
    )

    assert pushed_files(origin) == {
        ".gitkeep": "",
        f"{SERIES_A}.xml": "new A",
        "index.html": "index",
    }
    assert "1/1" in result


def test_pushes_nothing_when_output_is_unchanged(
    tmp_path: Path, origin: Path, checkout: Path
) -> None:
    before = git(origin, "rev-parse", "main")

    result = publish_bigcomics.publish(
        checkout,
        feed_list=feed_csv(tmp_path, SERIES_A),
        generate=writing({f"{SERIES_A}.xml": "old A"}, {SERIES_A: "A"}),
    )

    assert git(origin, "rev-parse", "main") == before
    assert "変更なし" in result


def test_fails_without_pushing_when_no_series_was_fetched(
    tmp_path: Path, origin: Path, checkout: Path
) -> None:
    # seed で index は書けてしまうので、全作品が取れなかったことは戻り値の空でしか分からない
    before = git(origin, "rev-parse", "main")

    with pytest.raises(RuntimeError, match="0/1"):
        publish_bigcomics.publish(
            checkout,
            feed_list=feed_csv(tmp_path, SERIES_A),
            generate=writing({"index.html": "index from seed"}, {}),
        )

    assert git(origin, "rev-parse", "main") == before


def test_generator_error_pushes_nothing(tmp_path: Path, origin: Path, checkout: Path) -> None:
    def broken(*, feed_list: Path, feeds_dir: Path) -> dict[str, str]:  # noqa: ARG001
        (feeds_dir / f"{SERIES_A}.xml").write_text("half written", encoding="utf-8")
        msg = "boom"
        raise ValueError(msg)

    before = git(origin, "rev-parse", "main")

    with pytest.raises(ValueError, match="boom"):
        publish_bigcomics.publish(checkout, feed_list=feed_csv(tmp_path, SERIES_A), generate=broken)

    assert git(origin, "rev-parse", "main") == before


def test_drops_feeds_removed_from_feed_csv(tmp_path: Path, origin: Path, checkout: Path) -> None:
    generate = writing({f"{SERIES_B}.xml": "B", "index.html": "index"}, {SERIES_B: "B"})

    publish_bigcomics.publish(checkout, feed_list=feed_csv(tmp_path, SERIES_B), generate=generate)

    assert set(pushed_files(origin)) == {".gitkeep", f"{SERIES_B}.xml", "index.html"}


def test_reports_partial_fetch(tmp_path: Path, origin: Path, checkout: Path) -> None:
    generate = writing({f"{SERIES_B}.xml": "B"}, {SERIES_B: "B"})

    result = publish_bigcomics.publish(
        checkout, feed_list=feed_csv(tmp_path, SERIES_A, SERIES_B), generate=generate
    )

    assert "1/2" in result
    assert pushed_files(origin)[f"{SERIES_A}.xml"] == "old A"
