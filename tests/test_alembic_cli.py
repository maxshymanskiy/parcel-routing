import os
import subprocess
import sys
from pathlib import Path


def test_alembic_check_explains_missing_database_settings(tmp_path: Path) -> None:
    config = Path(__file__).resolve().parents[1] / "alembic.ini"
    environment = {
        name: value
        for name, value in os.environ.items()
        if not name.upper().startswith("APP_CONFIG__")
    }

    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(config), "check"],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )

    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert "Set APP_CONFIG__DB__URL" in output
    assert "copy .env.example to .env" in output
    assert "Traceback" not in output
