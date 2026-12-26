"""Optional browser check of the website without a connection, with two devices.

Requires Playwright and its Chromium browser."""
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
BASE = "http://127.0.0.1:15053"


def start(database):
    env = dict(os.environ, MYLIFE_DATABASE=database, MYLIFE_PORT="15053")
    env.pop("DATABASE_URL", None)
    server = subprocess.Popen([sys.executable, "app.py"], cwd=ROOT, env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try:
            urllib.request.urlopen(BASE + "/health", timeout=1).close()
            return server
        except OSError:
            time.sleep(.2)
    server.kill()
    raise RuntimeError("Server did not start")


def stop(server):
    server.terminate()
    server.wait(timeout=10)


def register(page, email):
    page.goto(BASE + "/register")
    page.get_by_label("Email").fill(email)
    page.get_by_label("Password (at least 10 characters)").fill("correct horse battery")
    page.get_by_label("Repeat password").fill("correct horse battery")
    page.get_by_role("button", name="Create account").click()
    page.wait_for_url(BASE + "/")


def sign_in(page, email):
    page.goto(BASE + "/login")
    page.get_by_label("Email").fill(email)
    page.get_by_label("Password").fill("correct horse battery")
    page.get_by_role("button", name="Sign in").click()
    page.wait_for_url(BASE + "/")


# After sending, a page refreshes itself. Navigating during that refresh can hang,
# so the steps below first wait for something only the refreshed page shows.
def all_sent(page):
    wait_until(page, "!Object.keys(localStorage).some(key => key.startsWith('mylife-change-'))")
    page.wait_for_load_state()


def titles(page, kind="tasks"):
    return [row["title"] for row in page.request.get(f"{BASE}/api/v1/records/{kind}").json()]


def add(page, title):
    page.get_by_role("button", name="+ Add record").click()
    page.locator("dialog[open] input[name=title]").fill(title)
    page.locator("dialog[open]").get_by_role("button", name="Save").click()


def edit(page, **values):
    page.locator(".record").get_by_role("button", name="Edit").first.click()
    for name, value in values.items():
        page.locator(f"dialog[open] [name={name}]").fill(value)
    page.locator("dialog[open]").get_by_role("button", name="Save").click()


def run(browser, database):
    phone, laptop = browser.new_context().new_page(), browser.new_context().new_page()
    errors = []
    server = start(database)
    try:
        for page in (phone, laptop):
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("dialog", lambda dialog: dialog.accept())
        register(phone, "offline@example.test")
        sign_in(laptop, "offline@example.test")
        phone.evaluate("navigator.serviceWorker.ready.then(() => true)")
        wait_until(phone, "localStorage.getItem('mylife-types')")

        # The server goes away while a page is open, then the page is reloaded.
        phone.goto(BASE + "/page/tasks")
        stop(server)
        add(phone, "Written offline")
        phone.get_by_text("1 change is waiting on this device").wait_for()
        phone.goto(BASE + "/page/tasks")
        phone.get_by_text("New · Tasks · Written offline").wait_for()
        phone.locator("#kind").select_option("expenses")
        phone.locator("[name=title]").fill("Bus")
        phone.locator("[name=amount]").fill("40")
        phone.get_by_role("button", name="Save on this device").click()
        phone.get_by_text("2 changes are waiting on this device").wait_for()
        if os.environ.get("SCREENSHOTS"):
            phone.screenshot(path=os.environ["SCREENSHOTS"] + "/offline-page.png", full_page=True)
        if os.environ.get("AXE_SCRIPT"):
            phone.evaluate(Path(os.environ["AXE_SCRIPT"]).read_text(encoding="utf-8"))
            found = phone.evaluate("async () => (await axe.run({runOnly:['wcag2a','wcag2aa','wcag21aa']})).violations"
                                   ".map(v => v.id + ' ' + v.nodes[0].html)")
            assert not found, found
        # Coming back needs no action from the person.
        server = start(database)
        all_sent(phone)
        phone.get_by_text("Written offline", exact=True).first.wait_for()
        assert (titles(phone), titles(phone, "expenses")) == (["Written offline"], ["Bus"])

        # The server saves the record but its reply is lost, so it is sent again.
        def lose_reply(route):
            if route.request.method == "POST":
                route.fetch()
                route.abort()
            else:
                route.continue_()
        phone.route("**/api/v1/records/**", lose_reply)
        phone.goto(BASE + "/page/tasks")
        add(phone, "Reply lost")
        phone.get_by_text("1 change is waiting on this device").wait_for()
        phone.unroute("**/api/v1/records/**")
        phone.reload()
        all_sent(phone)
        assert titles(phone) == ["Reply lost", "Written offline"]

        # Both devices change one record. Different fields are combined, the same field is asked about.
        laptop.goto(BASE + "/page/tasks")
        phone.goto(BASE + "/page/tasks")
        phone.route("**/api/v1/**", lambda route: route.abort())
        edit(phone, title="Phone title")
        phone.get_by_text("Edit · Tasks · Phone title").wait_for()
        edit(phone, category="Phone category")  # Added to the change that is already waiting.
        phone.get_by_text("1 change is waiting on this device").wait_for()
        edit(laptop, title="Laptop title", due="2030-01-02")
        wait_until(laptop, "!document.querySelector('dialog[open]')")
        laptop.wait_for_load_state()
        assert "Laptop title" in titles(laptop)
        phone.unroute("**/api/v1/**")
        phone.evaluate("sendPending()")
        phone.get_by_text("Title: yours is Phone title, the server has Laptop title").wait_for()
        assert "Laptop title" in titles(phone)
        if os.environ.get("SCREENSHOTS"):
            phone.screenshot(path=os.environ["SCREENSHOTS"] + "/choose-version.png")
        phone.get_by_role("button", name="Keep mine").click()
        all_sent(phone)
        phone.locator(".record").get_by_text("Phone title", exact=True).wait_for()
        row = phone.request.get(BASE + "/api/v1/records/tasks").json()[0]
        assert (row["title"], row["due"], row["category"]) == ("Phone title", "2030-01-02", "Phone category"), row

        # Unsent changes are never shown to, or sent as, another account.
        phone.route("**/api/v1/**", lambda route: route.abort())
        add(phone, "Private to the first person")
        phone.get_by_text("1 change is waiting on this device").wait_for()
        phone.unroute("**/api/v1/**")
        phone.context.clear_cookies()  # As when a session expires.
        register(phone, "second@example.test")
        phone.goto(BASE + "/page/tasks")
        phone.evaluate("sendPending()")
        assert phone.locator("#pending").is_hidden() and titles(phone) == []
        phone.context.clear_cookies()
        sign_in(phone, "offline@example.test")
        all_sent(phone)
        phone.locator(".grid").get_by_text("Private to the first person").first.wait_for()
        phone.goto(BASE + "/page/tasks")

        # Signing out removes what is left on the device.
        phone.route("**/api/v1/**", lambda route: route.abort())
        add(phone, "Never sent")
        phone.get_by_text("1 change is waiting on this device").wait_for()
        phone.unroute("**/api/v1/**")
        phone.evaluate("document.querySelector('aside form button').click()")
        phone.wait_for_url(BASE + "/login")
        assert not [key for key in phone.evaluate("Object.keys(localStorage)") if key.startswith("mylife-change")]
        assert not errors, errors
    except Exception:
        for name, page in (("phone", phone), ("laptop", laptop)):
            print(name, page.url, page.locator("body").inner_text()[:1500], errors, file=sys.stderr)
        raise
    finally:
        stop(server)


with tempfile.TemporaryDirectory(dir=ROOT) as temp:
    with sync_playwright() as p:
        chrome = p.chromium.launch(channel="chrome")
        try:
            run(chrome, str(Path(temp) / "offline.db"))
        finally:
            chrome.close()
    print("Offline entry, reconnection, lost replies, two devices and account separation checks passed")
