import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy.exc import SQLAlchemyError

from tools.delengine import __main__ as cli
from tools.delengine.snapshot import Snapshot

SAMPLE = Path(__file__).parent / "fixtures" / "delengine-snapshot.json"
BACKEND = Path(__file__).parents[1]


def test_cli_help_without_database_settings(tmp_path: Path) -> None:
    environment = {
        name: value
        for name, value in os.environ.items()
        if not name.upper().startswith("APP_CONFIG__")
    }
    environment["PYTHONPATH"] = str(BACKEND)
    result = subprocess.run(
        [sys.executable, "-m", "tools.delengine", "--help"],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )

    assert result.returncode == 0
    assert "Import a DelEngine pickup-point snapshot." in result.stdout


def test_cli_imports_a_complete_snapshot(monkeypatch, capsys) -> None:
    async def save_snapshot(snapshot: Snapshot) -> int:
        assert snapshot.city_katottg == "UA56060470010041018"
        assert len(snapshot.carriers[0].points) == 2
        return 2

    monkeypatch.setattr(cli, "save_snapshot", save_snapshot)

    cli.main([str(SAMPLE)])

    assert "2 pickup point(s) inserted or updated" in capsys.readouterr().out


def test_cli_rejects_incomplete_snapshot_before_accessing_database(
    tmp_path, monkeypatch, capsys
) -> None:
    document = json.loads(SAMPLE.read_text(encoding="utf-8"))
    document["carriers"][0]["pages"].pop()
    incomplete = tmp_path / "incomplete.json"
    incomplete.write_text(json.dumps(document), encoding="utf-8")

    async def unexpected_write(snapshot: Snapshot) -> int:
        pytest.fail("The database must only receive validated snapshots")

    monkeypatch.setattr(cli, "save_snapshot", unexpected_write)

    with pytest.raises(SystemExit) as error:
        cli.main([str(incomplete)])

    assert error.value.code == 1
    assert "Import failed" in capsys.readouterr().err


def test_cli_reports_database_failure_without_driver_details(
    monkeypatch, capsys
) -> None:
    async def unavailable(snapshot: Snapshot) -> int:
        raise SQLAlchemyError("private driver diagnostic")

    monkeypatch.setattr(cli, "save_snapshot", unavailable)

    with pytest.raises(SystemExit) as error:
        cli.main([str(SAMPLE)])

    assert error.value.code == 1
    stderr = capsys.readouterr().err
    assert "check the database connection" in stderr
    assert "private driver diagnostic" not in stderr
