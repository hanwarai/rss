import json
from pathlib import Path

import pytest

from tools import mutate


def make_project(root: Path) -> Path:
    (root / "mod.py").write_text("VALUE = 1\n", encoding="utf-8")
    (root / "test_mod.py").write_text(
        "import mod\n\n\ndef test_value():\n    assert mod.VALUE == 1\n", encoding="utf-8"
    )
    spec = root / "spec.json"
    spec.write_text(
        json.dumps(
            {
                "target": "mod.py",
                "tests": "test_mod.py",
                # 同じ長さの置換。.pyc の鮮度判定 (mtime の秒 + サイズ) を素通りしうる形
                "mutations": [{"name": "two", "old": "VALUE = 1", "new": "VALUE = 2"}],
            }
        ),
        encoding="utf-8",
    )
    return spec


def test_reports_killed_mutation_and_restores_source(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = make_project(tmp_path)

    assert mutate.main(str(spec), root=tmp_path) == 0

    assert "KILLED   two" in capsys.readouterr().out
    assert (tmp_path / "mod.py").read_text(encoding="utf-8") == "VALUE = 1\n"


def test_leaves_no_bytecode_of_the_mutant(tmp_path: Path) -> None:
    # 変異の .pyc が残ると、元に戻した後のテストが変異のまま走る (bigcomics の移植で実際に起きた)
    spec = make_project(tmp_path)

    mutate.main(str(spec), root=tmp_path)

    assert not list(tmp_path.glob("__pycache__/mod.*.pyc"))
