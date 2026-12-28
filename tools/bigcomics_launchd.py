"""bigcomics の定期実行 (毎日 9 時と 21 時) を Mac の launchd に登録する。

使い方: uv run python -m tools.bigcomics_launchd install|run|uninstall
install は台本をコピーして登録し、run は時刻を待たずに 1 回動かす。
install --routine /usr/bin/false で登録して run すると、失敗時の通知を試せる。
"""

from __future__ import annotations

import argparse
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

LABEL = "com.hanwarai.bigcomics-rss"
TOOLS = Path(__file__).parent


def plist_file(home: Path) -> Path:
    return home / "Library/LaunchAgents" / f"{LABEL}.plist"


def write_files(home: Path, *, routine: Path | None = None) -> Path:
    # 作業コピーの台本を直接指さない。ブランチの切り替えで台本が消えると、通知も出ずに止まる
    installed = home / "Library/Application Support/bigcomics-rss"
    logs = home / "Library/Logs"
    plist = plist_file(home)
    for directory in (installed, logs, plist.parent):
        directory.mkdir(parents=True, exist_ok=True)
    for name in ("bigcomics-launchd.sh", "bigcomics-routine.sh"):
        shutil.copy2(TOOLS / name, installed / name)

    log = str(logs / "bigcomics-rss.log")
    job = {
        "Label": LABEL,
        "ProgramArguments": [
            str(installed / "bigcomics-launchd.sh"),
            str(routine or installed / "bigcomics-routine.sh"),
        ],
        "StartCalendarInterval": [{"Hour": 9, "Minute": 0}, {"Hour": 21, "Minute": 0}],
        "EnvironmentVariables": {
            "PATH": f"{home}/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin",
        },
        "StandardOutPath": log,
        "StandardErrorPath": log,
    }
    plist.write_bytes(plistlib.dumps(job))
    return plist


def launchctl(*args: str, check: bool = True) -> None:
    subprocess.run(["/bin/launchctl", *args], check=check)  # noqa: S603


def main(argv: list[str], *, home: Path | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["install", "run", "uninstall"])
    parser.add_argument("--routine", type=Path)
    args = parser.parse_args(argv)
    home = home or Path.home()
    domain = f"gui/{os.getuid()}"
    service = f"{domain}/{LABEL}"

    if args.command == "run":
        launchctl("kickstart", service)
        return 0

    # 未登録なら bootout は失敗するが、それで構わない
    launchctl("bootout", service, check=False)
    if args.command == "install":
        launchctl("bootstrap", domain, str(write_files(home, routine=args.routine)))
    else:
        plist_file(home).unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
