"""Register in a browser and confirm the address from a really delivered email.

A small mail server on this computer requires STARTTLS and a password, as Gmail
does. Requires Playwright with Chrome, and the openssl command.
"""
import base64
import os
from pathlib import Path
import re
import socketserver
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from email import message_from_string, policy
import urllib.request

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
URL = "http://127.0.0.1:15056"
USER, PASSWORD = "sender@example.test", "app-password"
inbox = []


class Mail(socketserver.StreamRequestHandler):
    def say(self, text):
        self.wfile.write(text.encode() + b"\r\n")

    def handle(self):
        encrypted = allowed = False
        self.say("220 localhost")
        while line := self.rfile.readline().decode().strip():
            verb = line.split()[0].upper()
            if verb == "EHLO":
                self.say("250-localhost\r\n250 " + ("AUTH PLAIN" if encrypted else "STARTTLS"))
            elif verb == "STARTTLS":
                self.say("220 go ahead")
                secure = self.server.tls.wrap_socket(self.connection, server_side=True)
                self.rfile, self.wfile, encrypted = secure.makefile("rb"), secure.makefile("wb", 0), True
            elif verb == "AUTH" and encrypted:
                _, user, password = base64.b64decode(line.split()[2]).decode().split("\0")
                allowed = (user, password) == (USER, PASSWORD)
                self.say("235 ok" if allowed else "535 no")
            elif verb in ("MAIL", "RCPT") and allowed:
                self.say("250 ok")
            elif verb == "DATA" and allowed:
                self.say("354 send it")
                body = []
                while (part := self.rfile.readline().decode()) != ".\r\n":
                    body.append(part)
                inbox.append(message_from_string("".join(body), policy=policy.default))
                self.say("250 ok")
            elif verb == "QUIT":
                return self.say("221 bye")
            else:
                self.say("530 not allowed")


def newest_link(count):
    for _ in range(50):
        if len(inbox) >= count:
            return re.search(r"http://\S+", inbox[-1].get_content()).group()
        time.sleep(.1)
    raise AssertionError("The email did not arrive")


with tempfile.TemporaryDirectory(dir=ROOT) as temp:
    cert, key = Path(temp) / "cert.pem", Path(temp) / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=localhost",
                    "-addext", "subjectAltName=DNS:localhost", "-keyout", key, "-out", cert],
                   check=True, capture_output=True)
    socketserver.ThreadingTCPServer.daemon_threads = True
    mail = socketserver.ThreadingTCPServer(("localhost", 0), Mail)
    mail.tls = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    mail.tls.load_cert_chain(cert, key)
    threading.Thread(target=mail.serve_forever, daemon=True).start()
    env = dict(os.environ, MYLIFE_DATABASE=str(Path(temp) / "email.db"), MYLIFE_PORT="15056", SSL_CERT_FILE=str(cert),
               MYLIFE_BASE_URL=URL, MYLIFE_SMTP_HOST="localhost", MYLIFE_SMTP_PORT=str(mail.server_address[1]),
               MYLIFE_SMTP_USER=USER, MYLIFE_SMTP_PASSWORD=PASSWORD, MYLIFE_SMTP_FROM=USER)
    env.pop("DATABASE_URL", None)
    server = subprocess.Popen([sys.executable, "app.py"], cwd=ROOT, env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                urllib.request.urlopen(URL + "/health", timeout=1).close()
                break
            except OSError:
                time.sleep(.2)
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome")
            page = browser.new_page(viewport={"width": 390, "height": 844})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))

            def check_page(name):
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), name
                if os.environ.get("AXE_SCRIPT"):
                    page.evaluate(Path(os.environ["AXE_SCRIPT"]).read_text(encoding="utf-8"))
                    found = page.evaluate("async () => (await axe.run({runOnly:['wcag2a','wcag2aa','wcag21aa']}))"
                                          ".violations.map(v => v.id)")
                    assert not found, (name, found)
                if os.environ.get("SCREENSHOTS"):
                    page.screenshot(path=Path(os.environ["SCREENSHOTS"]) / f"{name}.png")

            page.goto(URL + "/register")
            page.get_by_label("Email").fill("new.person@example.test")
            page.get_by_label("Password (at least 10 characters)").fill("correct horse battery")
            page.get_by_label("Repeat password").fill("correct horse battery")
            page.get_by_role("button", name="Create account").click()
            page.wait_for_url(URL + "/confirm-email")
            assert not page.get_by_role("button", name="Confirm my email").is_visible()
            first = newest_link(1)
            assert inbox[0]["To"] == "new.person@example.test"
            check_page("waiting")
            page.get_by_role("button", name="Send the link again").click()
            page.get_by_text("We sent a new link").wait_for()
            assert newest_link(2) != first
            page.goto("about:blank")
            page.goto(first)
            button = page.get_by_role("button", name="Confirm my email")
            button.wait_for()
            assert page.url == URL + "/confirm-email", "The token stayed in the address bar"
            assert not page.get_by_role("button", name="Send the link again").is_visible()
            check_page("confirm")
            button.click()
            page.get_by_text("Your email address is confirmed.").wait_for()
            check_page("done")
            page.get_by_role("link", name="Open MyLife OS").click()
            page.wait_for_url(URL + "/")
            assert not errors, errors
            browser.close()
        print("Email confirmation check passed")
    finally:
        server.terminate()
        server.wait(timeout=10)
        mail.shutdown()
