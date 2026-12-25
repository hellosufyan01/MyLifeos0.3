"""Optional browser check. Requires Playwright and its Chromium browser."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(dir=ROOT) as temp:
    env = dict(os.environ, MYLIFE_DATABASE=str(Path(temp) / "browser.db"), MYLIFE_PORT="15052")
    env.pop("DATABASE_URL", None)
    server = subprocess.Popen([sys.executable, "app.py"], cwd=ROOT, env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                urllib.request.urlopen("http://127.0.0.1:15052/health", timeout=1).close()
                break
            except OSError:
                time.sleep(.2)
        else:
            raise RuntimeError("Server did not start")
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome")
            page = browser.new_page(viewport={"width":390,"height":844})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto("http://127.0.0.1:15052/")
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.get_by_label("Toggle navigation").click()
            page.get_by_role("link", name="Tasks", exact=True).click()
            page.get_by_role("button", name="+ Add record").click()
            page.locator("dialog[open] input[name=title]").fill("Browser test")
            page.locator("dialog[open]").get_by_role("button", name="Save").click()
            page.get_by_text("Browser test", exact=True).first.wait_for()
            page.goto("http://127.0.0.1:15052/page/analytics")
            assert page.locator("canvas").count() > 0
            assert page.evaluate("typeof Chart !== 'undefined'")
            page.goto("http://127.0.0.1:15052/planner")
            page.locator("#water-form button").click()
            page.get_by_text("250 ml logged today").wait_for()
            page.get_by_role("link", name="Open task calendar and board").click()
            page.get_by_text("Browser test", exact=True).first.wait_for()
            page.locator("#view").select_option("week")
            page.locator("#search").fill("Browser test")
            page.get_by_role("button", name="Complete", exact=True).click()
            page.get_by_text("Completed", exact=True).wait_for()
            paths=["/","/page/habits","/page/tasks","/page/finances","/page/goals","/page/analytics",
                   "/page/fitness","/page/nutrition","/page/study","/page/sleep","/page/mood",
                   "/page/routine","/page/settings","/planner","/calendar"]
            for width in (320,360,390,430,1280):
                page.set_viewport_size({"width":width,"height":850})
                for path in paths:
                    assert page.goto("http://127.0.0.1:15052"+path).status == 200, path
                    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), (width,path)
            page.goto("http://127.0.0.1:15052/page/tasks")
            page.get_by_role("button", name="+ Add record").click()
            page.locator("dialog[open] input[name=title]").fill("Unsaved draft")
            page.request.post("http://127.0.0.1:15052/api/v1/tasks",data={"title":"Other device"})
            page.evaluate("checkForUpdates()")
            assert page.locator("#updates-available").is_visible()
            assert page.locator("dialog[open] input[name=title]").input_value()=="Unsaved draft"
            page.locator("dialog[open] button[type=button]").click()
            page.locator("#updates-available").click()
            page.get_by_text("Other device",exact=True).first.wait_for()
            page.goto("http://127.0.0.1:15052/page/finances")
            page.locator("button[onclick=\"openForm('budgets')\"]").click()
            assert page.locator("dialog[open] input[name=title]").get_attribute("type")=="month"
            page.locator("dialog[open] input[name=amount]").fill("500")
            page.locator("dialog[open]").get_by_role("button", name="Save").click()
            page.get_by_text("₹500.00").first.wait_for()
            page.locator("button[onclick=\"openForm('budgets')\"]").click()
            page.locator("dialog[open] input[name=amount]").fill("900")
            page.locator("dialog[open]").get_by_role("button", name="Save").click()
            page.get_by_text("already exists").wait_for()
            assert not errors, errors
            browser.close()
        print("Mobile browser, task form, chart, planner and calendar checks passed")
    finally:
        server.terminate()
        server.wait(timeout=10)


