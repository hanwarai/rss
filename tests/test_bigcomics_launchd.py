import os
import plistlib
import subprocess
from pathlib import Path

import pytest

from tools import bigcomics_launchd

WRAPPER = Path(bigcomics_launchd.__file__).with_name("bigcomics-launchd.sh")


def script(path: Path, body: str) -> Path:
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def run_wrapper(tmp_path: Path, routine_body: str) -> tuple[int, str, str]:
    stubs = tmp_path / "bin"
    stubs.mkdir()
    notified = tmp_path / "notified"
    script(stubs / "terminal-notifier", f'echo "$@" >> "{notified}"')
    result = subprocess.run(
        [str(WRAPPER), str(script(tmp_path / "routine", routine_body))],
        check=False,
        capture_output=True,
        text=True,
        env={"PATH": f"{stubs}:/usr/bin:/bin"},
    )
    text = notified.read_text(encoding="utf-8") if notified.exists() else ""
    return result.returncode, text, result.stdout


def test_success_does_not_notify(tmp_path: Path) -> None:
    code, notified, out = run_wrapper(tmp_path, "echo done")

    assert code == 0
    assert notified == ""
    assert "done" in out


def test_failure_notifies_and_keeps_exit_code(tmp_path: Path) -> None:
    code, notified, out = run_wrapper(tmp_path, "exit 7")

    assert code == 7
    assert "bigcomics" in notified
    assert "7" in notified
    assert "exit 7" in out


def test_broken_notifier_does_not_hide_exit_code(tmp_path: Path) -> None:
    stubs = tmp_path / "bin"
    stubs.mkdir()
    script(stubs / "terminal-notifier", "exit 1")

    result = subprocess.run(
        [str(WRAPPER), str(script(tmp_path / "routine", "exit 7"))],
        check=False,
        capture_output=True,
        env={"PATH": f"{stubs}:/usr/bin:/bin"},
    )

    assert result.returncode == 7


def test_install_files_do_not_depend_on_the_checkout(tmp_path: Path) -> None:
    plist_path = bigcomics_launchd.write_files(tmp_path)

    job = plistlib.loads(plist_path.read_bytes())
    assert plist_path == tmp_path / "Library/LaunchAgents" / f"{job['Label']}.plist"
    assert len(job["ProgramArguments"]) == 2
    for arg in job["ProgramArguments"]:
        assert Path(arg).is_relative_to(tmp_path)
        assert os.access(arg, os.X_OK)
    assert Path(job["StandardOutPath"]).parent.is_dir()
    assert Path(job["StandardErrorPath"]).parent.is_dir()


def test_runs_at_9_and_21_only(tmp_path: Path) -> None:
    job = plistlib.loads(bigcomics_launchd.write_files(tmp_path).read_bytes())

    assert job["StartCalendarInterval"] == [
        {"Hour": 9, "Minute": 0},
        {"Hour": 21, "Minute": 0},
    ]
    assert not job.get("RunAtLoad", False)


def test_path_reaches_uv_and_the_notifier(tmp_path: Path) -> None:
    # launchd の既定 PATH には ~/.local/bin (uv) も Homebrew (terminal-notifier) も無い
    job = plistlib.loads(bigcomics_launchd.write_files(tmp_path).read_bytes())

    path = job["EnvironmentVariables"]["PATH"].split(":")
    assert {str(tmp_path / ".local/bin"), "/opt/homebrew/bin", "/usr/bin", "/bin"} <= set(path)


def test_routine_can_be_replaced_to_rehearse_failure(tmp_path: Path) -> None:
    plist_path = bigcomics_launchd.write_files(tmp_path, routine=Path("/usr/bin/false"))

    job = plistlib.loads(plist_path.read_bytes())
    assert job["ProgramArguments"][1] == "/usr/bin/false"


@pytest.mark.parametrize("command", ["install", "run", "uninstall"])
def test_launchctl_calls(command: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []

    def fake(*args: str, check: bool = True) -> None:  # noqa: ARG001
        calls.append(args)

    monkeypatch.setattr(bigcomics_launchd, "launchctl", fake)

    assert bigcomics_launchd.main([command], home=tmp_path) == 0

    domain = f"gui/{os.getuid()}"
    service = f"{domain}/{bigcomics_launchd.LABEL}"
    plist = tmp_path / "Library/LaunchAgents" / f"{bigcomics_launchd.LABEL}.plist"
    assert (
        calls
        == {
            "install": [("bootout", service), ("bootstrap", domain, str(plist))],
            "run": [("kickstart", service)],
            "uninstall": [("bootout", service)],
        }[command]
    )
    assert plist.exists() == (command == "install")
