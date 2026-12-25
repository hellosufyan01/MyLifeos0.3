"""Run a one-click launcher and check that it serves the demo.

Usage: python tests/launcher_check.py COMMAND [ARGUMENT ...]
Needs internet access the first time, because the launcher installs packages.
"""
from http.cookiejar import CookieJar
import os
from pathlib import Path
import subprocess
import sys
import time
import re
from urllib.parse import urlencode
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
PORT = "15054"
URL = f"http://127.0.0.1:{PORT}"
env = dict(os.environ, MYLIFE_NO_BROWSER="1", MYLIFE_TEST_SERVER="1", MYLIFE_DEMO_PORT=PORT)
personal = ROOT / "mylife_v03.db"
before = personal.read_bytes() if personal.exists() else None
browser = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
process = subprocess.Popen(sys.argv[1:], cwd=ROOT, env=env, stdin=subprocess.DEVNULL)
try:
    for _ in range(900):
        try:
            page = browser.open(URL + "/login", timeout=2).read().decode()
        except OSError:
            assert process.poll() is None, "The launcher stopped early"
            time.sleep(.2)
            continue
        # The sign-in page offers the demo account, so one press is enough.
        fields = dict(re.findall(r'name="(\w+)"[^>]*?value="([^"]*)"', page))
        browser.open(URL + "/login", urlencode(fields).encode(), timeout=10)
        routine = browser.open(URL + "/page/routine", timeout=10).read()
        assert b"Morning walk" in routine, "The demo records are missing"
        break
    else:
        raise RuntimeError("The launcher did not start the app")
finally:
    code = process.wait(timeout=60)
assert code == 0, f"The launcher ended with code {code}"
assert (personal.read_bytes() if personal.exists() else None) == before, "Personal data was touched"
print("One-click demo launcher check passed")
