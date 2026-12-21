"""Windows startup smoke test using a disposable database."""
import os
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(dir=ROOT) as temp:
    env = dict(os.environ, MYLIFE_DATABASE=str(Path(temp) / "startup.db"),
               MYLIFE_PORT="15053", MYLIFE_NO_BROWSER="1", MYLIFE_TEST_SERVER="1")
    env.pop("DATABASE_URL", None)
    command = ["cmd", "/c", "Start_MyLife_OS.bat"]
    process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                with urllib.request.urlopen("http://127.0.0.1:15053/health", timeout=1) as response:
                    assert b"MyLife OS 0.3" in response.read()
                break
            except OSError:
                if process.poll() is not None:
                    raise RuntimeError("Startup exited early")
                time.sleep(.2)
        else:
            raise RuntimeError("Startup timed out")
        duplicate = subprocess.run(command, cwd=ROOT, env=env, timeout=15, capture_output=True)
        assert duplicate.returncode == 0
        print("Batch startup and duplicate-instance checks passed")
    finally:
        process.wait(timeout=20)


