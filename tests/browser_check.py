"""Optional browser check. Requires Playwright and its Chromium browser."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request

from playwright.sync_api import sync_playwright

from waiting import wait_until

ROOT = Path(__file__).resolve().parents[1]
PAGES = ("/", "/page/tasks", "/page/habits", "/page/finances", "/page/goals", "/page/analytics", "/page/routine",
         "/page/mood", "/page/nutrition", "/page/settings", "/planner", "/calendar", "/reports", "/privacy", "/terms", "/page/missing")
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
            assert page.url.startswith("http://127.0.0.1:15052/login")
            for width in (320, 1280):
                page.set_viewport_size({"width":width,"height":844})
                for path in ("/login", "/register", "/forgot-password", "/reset-password", "/privacy", "/terms"):
                    assert page.goto("http://127.0.0.1:15052"+path).status == 200, path
                    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), (width,path)
            page.set_viewport_size({"width":390,"height":844})
            page.goto("http://127.0.0.1:15052/register")
            page.get_by_label("Email").fill("browser@example.test")
            page.get_by_label("Password (at least 10 characters)").fill("correct horse battery")
            page.get_by_label("Repeat password").fill("correct horse battery")
            page.get_by_role("button", name="Create account").click()
            page.wait_for_url("http://127.0.0.1:15052/")
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.get_by_role("button", name="Menu").click()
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
            csrf = page.locator("meta[name=csrf-token]").get_attribute("content")
            assert page.request.post("http://127.0.0.1:15052/api/v1/tasks",data={"title":"Other device"},
                                     headers={"X-CSRF-Token": csrf}).status == 201
            page.evaluate("checkForUpdates()")
            assert page.locator("#updates-available").is_visible()
            assert page.locator("dialog[open] input[name=title]").input_value()=="Unsaved draft"
            page.locator("dialog[open] button[type=button]").click()
            page.locator("#updates-available").click()
            page.get_by_text("Other device",exact=True).first.wait_for()
            page.goto("http://127.0.0.1:15052/page/finances")
            page.locator("button[data-do=new][data-key=budgets]").click()
            assert page.locator("dialog[open] input[name=title]").get_attribute("type")=="month"
            page.locator("dialog[open] input[name=amount]").fill("500")
            page.locator("dialog[open]").get_by_role("button", name="Save").click()
            page.get_by_text("₹500.00").first.wait_for()
            page.locator("button[data-do=new][data-key=budgets]").click()
            page.locator("dialog[open] input[name=amount]").fill("900")
            page.locator("dialog[open]").get_by_role("button", name="Save").click()
            page.get_by_text("already exists").wait_for()
            page.goto("http://127.0.0.1:15052/")
            page.locator("form.quick [name=title]").fill("Quick lunch")
            page.locator("form.quick [name=amount]").fill("80")
            page.locator("form.quick").get_by_role("button", name="Add").click()
            page.get_by_text("Quick lunch").first.wait_for()
            page.get_by_role("button", name="+ 250 ml").click()
            page.get_by_text("Added 250 ml of water.").wait_for()
            for title in ("Bulk one", "Bulk two"):
                page.request.post("http://127.0.0.1:15052/record/tasks", form={"title":title}, headers={"X-CSRF-Token":csrf})
            page.goto("http://127.0.0.1:15052/page/tasks?q=bulk")
            for title in ("Bulk one", "Bulk two"):
                page.get_by_label("Select "+title).check()
            page.get_by_text("2 selected").wait_for()
            page.locator(".bulk").get_by_role("button", name="Mark done").click()
            page.get_by_text("2 records marked done.").wait_for()
            for path in ("/reports?period=weekly", "/page/routine", "/page/tasks", "/"):
                page.goto("http://127.0.0.1:15052"+path)
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), path
            assert page.evaluate("document.documentElement.dataset.theme") == "dark"
            page.get_by_role("button", name="Switch between light and dark").click()
            page.reload()
            assert page.evaluate("document.documentElement.dataset.theme") == "light"
            page.set_viewport_size({"width":390,"height":844})
            page.locator(".tabs").get_by_role("button", name="Add").click()
            page.locator("#add-menu").get_by_role("link", name="Expense").click(timeout=4000)
            page.locator("dialog[open] input[name=amount]").wait_for()
            page.goto("http://127.0.0.1:15052/page/goals")
            page.get_by_role("button", name="+ Add record").click()
            page.locator("dialog[open] input[name=title]").fill("Goal with steps")
            page.locator("dialog[open] textarea[name=milestones]").fill("First step\nSecond step")
            page.locator("dialog[open]").get_by_role("button", name="Save").click()
            page.get_by_role("button", name="First step").click()
            page.get_by_text("1 of 2 milestones done. Progress is now 50%.").wait_for()
            page.goto("http://127.0.0.1:15052/page/settings")
            for _ in range(2):
                page.get_by_role("button", name="Move Priorities up").click()
            page.get_by_role("button", name="Save dashboard layout").click()
            wait_until(page, "document.querySelectorAll('#widget-order input')[1]?.value === 'priorities'"
                             " && performance.getEntriesByType('navigation')[0].type === 'reload'")
            page.goto("http://127.0.0.1:15052/")
            assert page.locator(".grid h3").first.inner_text() == "Priorities"
            # Two quick presses save one record.
            page.route("**/api/v1/records/expenses", lambda route: (time.sleep(.5), route.continue_()))
            page.locator("form.quick [name=title]").fill("Pressed twice")
            page.locator("form.quick [name=amount]").fill("5")
            page.evaluate("() => { const b = document.querySelector('form.quick button'); b.click(); b.click(); }")
            page.get_by_text("Pressed twice").first.wait_for()
            page.unroute("**/api/v1/records/expenses")
            saved = page.request.get("http://127.0.0.1:15052/api/v1/records/expenses").json()
            assert [row["title"] for row in saved].count("Pressed twice") == 1
            # AXE_SCRIPT is the path of axe.min.js from the axe-core package.
            if os.environ.get("AXE_SCRIPT"):
                problems = []
                for theme in ("light", "dark"):
                    page.evaluate("theme => localStorage.setItem('theme', theme)", theme)
                    for path in PAGES:
                        page.goto("http://127.0.0.1:15052"+path)
                        page.wait_for_timeout(300)
                        page.evaluate(Path(os.environ["AXE_SCRIPT"]).read_text(encoding="utf-8"))
                        found = page.evaluate("async () => (await axe.run({runOnly:['wcag2a','wcag2aa','wcag21aa']})).violations"
                                              ".map(v => v.id + ' ' + v.nodes[0].html.slice(0, 160) + ' x' + v.nodes.length)")
                        problems += [f"{theme} {path} {item}" for item in found]
                assert not problems, "Accessibility problems:\n" + "\n".join(problems)
            page.goto("http://127.0.0.1:15052/page/settings")
            password = page.locator("form[action$='/auth/password']")
            password.get_by_label("Current password").fill("not the password")
            password.get_by_label("New password (at least 10 characters)", exact=True).fill("a newer long password")
            password.get_by_label("Repeat new password").fill("a newer long password")
            password.get_by_role("button").click()
            page.get_by_text("Your current password is incorrect.").wait_for()
            password.get_by_label("Current password").fill("correct horse battery")
            password.get_by_role("button").click()
            page.get_by_text("Password changed.").wait_for()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.get_by_role("button", name="Sign out on all devices").click()
            page.wait_for_url("http://127.0.0.1:15052/login")
            assert page.goto("http://127.0.0.1:15052/page/tasks") and "/login" in page.url
            page.get_by_label("Email").fill("browser@example.test")
            page.get_by_label("Password").fill("a newer long password")
            page.get_by_role("button", name="Sign in").click()
            page.wait_for_url("http://127.0.0.1:15052/page/tasks")
            page.goto("http://127.0.0.1:15052/page/settings")
            page.get_by_label("Your email").fill("browser@example.test")
            page.get_by_label("Your password").fill("a newer long password")
            page.on("dialog", lambda dialog: dialog.accept())
            page.get_by_role("button", name="Delete my account").click()
            page.wait_for_url("http://127.0.0.1:15052/login**")
            assert not errors, errors
            browser.close()
        print("Sign-up, sign-out, mobile browser, task form, chart, planner and calendar checks passed")
    finally:
        server.terminate()
        server.wait(timeout=10)


