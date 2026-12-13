"""テストが実装の要所を本当に検査しているかを、わざと壊して確かめる。

使い方: uv run python tools/mutate.py tools/mutations/<name>.json

JSON は {"target": 対象ファイル, "tests": pytest に渡すパス,
"mutations": [{"name", "old", "new"}, ...]}。パスはリポジトリ直下からの相対。
変異ごとに old を new に 1 か所置き換えて pytest を回し、落ちなかった (SURVIVED)
変異があれば exit 1。対象ファイルは最後に必ず元へ戻す。
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(spec_path: str, *, root: Path = ROOT) -> int:
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    target = root / spec["target"]
    original = target.read_text(encoding="utf-8")
    survived = 0
    try:
        for mutation in spec["mutations"]:
            if original.count(mutation["old"]) != 1:
                print(f"STALE    {mutation['name']}: old が 1 か所に定まらない")
                survived += 1
                continue
            target.write_text(original.replace(mutation["old"], mutation["new"]), encoding="utf-8")
            result = subprocess.run(  # noqa: S603
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    spec["tests"],
                    "-q",
                    "--no-cov",
                    "-p",
                    "no:cacheprovider",
                ],
                capture_output=True,
                text=True,
                check=False,
                cwd=root,
                # .pyc の鮮度は「mtime の秒 + サイズ」で判定される。同じ長さの置換を同じ秒に
                # 戻すと変異の .pyc が有効なまま残り、以後のテストが変異のまま走る
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
            killed = result.returncode != 0
            survived += not killed
            summary = result.stdout.strip().splitlines()[-1]
            print(f"{'KILLED  ' if killed else 'SURVIVED'} {mutation['name']}: {summary}")
    finally:
        target.write_text(original, encoding="utf-8")
        Path(importlib.util.cache_from_source(str(target))).unlink(missing_ok=True)
    return 1 if survived else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
