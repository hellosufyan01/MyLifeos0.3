"""Run a one-click launcher and check that it serves the demo.

Usage: python tests/launcher_check.py COMMAND [ARGUMENT ...]
Needs internet access the first time, because the launcher installs packages.
"""
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
PORT = "15054"
env = dict(os.environ, MYLIFE_NO_BROWSER="1", MYLIFE_TEST_SERVER="1", MYLIFE_DEMO_PORT=PORT)
personal = ROOT / "mylife_v03.db"
before = personal.read_bytes() if personal.exists() else None
process = subprocess.Popen(sys.argv[1:], cwd=ROOT, env=env, stdin=subprocess.DEVNULL)
try:
    for _ in range(900):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/page/routine", timeout=2) as response:
                assert b"Morning walk" in response.read(), "The demo records are missing"
            break
        except OSError:
            assert process.poll() is None, "The launcher stopped early"
            time.sleep(.2)
    else:
        raise RuntimeError("The launcher did not start the app")
finally:
    code = process.wait(timeout=60)
assert code == 0, f"The launcher ended with code {code}"
assert (personal.read_bytes() if personal.exists() else None) == before, "Personal data was touched"
print("One-click demo launcher check passed")
