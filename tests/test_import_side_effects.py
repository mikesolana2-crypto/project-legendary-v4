import os
import subprocess
import sys
from pathlib import Path


def test_importing_app_does_not_create_database_file(tmp_path):
    database = tmp_path / "must-not-exist-on-import.sqlite3"
    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["LEGENDARY_DB"] = str(database)
    env["APP_ENV"] = "development"
    result = subprocess.run(
        [sys.executable, "-c", "import app.main"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert not database.exists()
