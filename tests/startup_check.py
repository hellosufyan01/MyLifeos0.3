"""Windows startup smoke test using a disposable database."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import closing

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(dir=ROOT) as temp:
    env = dict(os.environ, MYLIFE_DATABASE=str(Path(temp) / "startup.db"),
               MYLIFE_PORT="15053", MYLIFE_NO_BROWSER="1", MYLIFE_TEST_SERVER="1")
    env.pop("DATABASE_URL", None)
    command = [sys.executable, str(ROOT / "launcher.py")]
    process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                with urllib.request.urlopen("http://127.0.0.1:15053/health", timeout=1) as response:
                    assert b"MyLife OS 0.3" in response.read()
                database = Path(env["MYLIFE_DATABASE"])
                assert database.is_file(), "First launch did not create its SQLite database"
                import sqlite3
                with closing(sqlite3.connect(database)) as connection:
                    assert connection.execute("SELECT version FROM schema_version WHERE id=1").fetchone()
                break
            except OSError:
                if process.poll() is not None:
                    raise RuntimeError("Startup exited early")
                time.sleep(.2)
        else:
            raise RuntimeError("Startup timed out")
        duplicate = subprocess.run(command, cwd=ROOT, env=env, timeout=15, capture_output=True)
        assert duplicate.returncode == 0
        print("Application startup, first-run SQLite initialization and duplicate-instance checks passed")
    finally:
        process.wait(timeout=20)


