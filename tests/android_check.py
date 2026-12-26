"""Drives the installed Android app in an emulator against a real server.

Usage: python tests/android_check.py APK [SCREENSHOT_DIR]. Needs adb and one running emulator.
The APK must allow plain HTTP, because the server runs next to the emulator.
With --starts before the APK, it only installs that file and opens it, for the build made for phones.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ElementTree

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "com.mylifeos.personal03"
SERVER = "http://127.0.0.1:5052"
EMAIL, PASSWORD = "phone@example.test", "correct-horse-battery"
SHOTS = Path(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[1] != "--starts" else None


def adb(*command, check=True):
    return subprocess.run(["adb", *command], check=check, capture_output=True, timeout=180).stdout


def shell(*command, check=True):
    return adb("shell", *command, check=check).decode("utf-8", "replace")


def nodes():
    # The dump fails while the screen is still moving.
    if "dumped" not in shell("uiautomator dump /sdcard/ui.xml 2>&1", check=False):
        return []
    return list(ElementTree.fromstring(shell("cat /sdcard/ui.xml")).iter("node"))


def find(text, exact=False):
    for node in nodes():
        for shown in (node.get("text", ""), node.get("content-desc", ""), node.get("hint", "")):
            if shown.lower() == text.lower() or not exact and text.lower() in shown.lower():
                return node
    return None


def wait(text, seconds=40, exact=False):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        node = find(text, exact)
        if node is not None:
            return node
        time.sleep(1)
    print("On the screen:", [n.get("text") or n.get("content-desc") for n in nodes() if n.get("text") or n.get("content-desc")])
    raise AssertionError("Never appeared: " + text)


def tap(text, switch=False):
    node = wait(text, exact=True)
    if switch:  # The label beside it has the same text and does nothing.
        node = next(n for n in nodes() if n.get("checkable") == "true" and n.get("content-desc") == text)
    left, top, right, bottom = map(int, re.findall(r"\d+", node.get("bounds")))
    shell("input", "tap", str((left + right) // 2), str((top + bottom) // 2))
    time.sleep(1)


def write(field, text):
    tap(field)
    shell("input", "text", text.replace(" ", "%s"))
    time.sleep(1)


def shot(name):
    if SHOTS:
        SHOTS.mkdir(parents=True, exist_ok=True)
        (SHOTS / (name + ".png")).write_bytes(adb("exec-out", "screencap", "-p"))


def open_app(page=""):
    shell("am", "start", "-W", "-a", "android.intent.action.VIEW", "-d", "mylifeos://" + page, PACKAGE)


def api(path, body=None, token=""):
    headers = {"Content-Type": "application/json"} | ({"Authorization": "Bearer " + token} if token else {})
    data = None if body is None else json.dumps(body).encode()
    with urllib.request.urlopen(urllib.request.Request(SERVER + path, data, headers), timeout=10) as response:
        return json.load(response)


def on_server(token, title, seconds=60):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if title in [task["title"] for task in api("/api/v1/tasks", token=token)]:
            return True
        time.sleep(2)
    return False


def done(text):
    print("PASS", text, flush=True)


def check(apk):
    adb("install", "-r", "-g", apk)
    asked = shell("dumpsys", "package", PACKAGE)
    for permission in ("SYSTEM_ALERT_WINDOW", "READ_EXTERNAL_STORAGE", "WRITE_EXTERNAL_STORAGE"):
        assert permission not in asked, permission
    done("installs, and asks for no storage or overlay permission")

    open_app()
    wait("MyLife OS")
    wait("Sign in on the Account screen")
    shot("1-first-start")
    done("starts")

    open_app("account")
    write("Email", EMAIL)
    write("Password", PASSWORD)
    tap("Create account")
    wait("Signed in as " + EMAIL)
    shot("2-account")
    token = api("/api/v1/auth/login", {"email": EMAIL, "password": PASSWORD})["token"]
    done("creates an account")

    open_app()
    write("New task", "Written online")
    tap("Add task")
    assert on_server(token, "Written online")
    done("a task reaches the server")

    shell("cmd", "connectivity", "airplane-mode", "enable")
    time.sleep(3)
    write("New task", "Written offline")
    tap("Add task")
    wait("Offline. Showing cached tasks.")
    wait("Written offline")
    shell("am", "force-stop", PACKAGE)
    open_app()
    wait("Written offline")
    wait("Written online")
    shot("3-offline")
    assert not on_server(token, "Written offline", 3)
    done("offline changes survive closing the app")

    shell("cmd", "connectivity", "airplane-mode", "disable")
    assert on_server(token, "Written offline", 120)
    done("offline changes are sent when the connection returns")

    open_app("notifications")
    tap("Notify me about my reminders", switch=True)
    wait("reminders are set for the next 7 days")
    shot("4-notifications")
    for _ in range(3):
        shell("input", "swipe", "500", "1700", "500", "500", "300")
    tap("Send a test now")
    shell("input", "keyevent", "KEYCODE_HOME")
    end = time.monotonic() + 60
    while "Notifications are working." not in shell("dumpsys notification --noredact"):
        assert time.monotonic() < end, "The notification never came"
        time.sleep(2)
    done("a notification arrives while the app is in the background")

    crashes = shell("logcat -b crash -d", check=False)
    assert PACKAGE not in crashes, crashes
    done("no crashes")


def check_starts(apk):
    adb("uninstall", PACKAGE, check=False)
    adb("install", apk)
    shell("logcat", "-c", check=False)
    shell("am", "start", "-W", "-n", PACKAGE + "/.MainActivity")
    try:
        wait("Add task", 150)  # Slow: the emulator translates a phone's processor.
    except AssertionError:
        print("Process:", shell("pidof", PACKAGE, check=False) or "not running")
        print(shell("logcat -d -t 150 *:W", check=False)[-8000:])
        raise
    done("the phone build installs and starts")


def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        env = os.environ | {"MYLIFE_DATABASE": str(Path(folder) / "phone.db"), "MYLIFE_ALLOW_REGISTRATION": "1"}
        server = subprocess.Popen([sys.executable, "-B", "-c", "from app import app; app.run(port=5052, threaded=True)"],
                                  cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(40):
                try:
                    urllib.request.urlopen(SERVER + "/login", timeout=2).close()
                    break
                except OSError:
                    time.sleep(.5)
            check(sys.argv[1])
        except BaseException:
            shot("failed")
            print(shell("logcat -d -t 80 *:E", check=False)[-6000:])
            raise
        finally:
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    if sys.argv[1] == "--starts":
        check_starts(sys.argv[2])
    else:
        main()
