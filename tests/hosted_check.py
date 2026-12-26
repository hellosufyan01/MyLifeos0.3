"""Check a hosted copy: sign in as the imported demo account and read a page.

Usage: python tests/hosted_check.py URL
Send X-Forwarded-Proto, as a host's proxy does, so Secure cookies are used.
"""
import re
import sys
import time
import urllib.request
import urllib.error
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from seed_demo_database import DEMO_EMAIL, DEMO_PASSWORD

URL, cookies = sys.argv[1], {}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


browser = urllib.request.build_opener(NoRedirect)


def visit(path, data=None):
    headers = {"X-Forwarded-Proto": "https", "Cookie": "; ".join(f"{k}={v}" for k, v in cookies.items())}
    request = urllib.request.Request(URL + path, urlencode(data).encode() if data else None, headers)
    try:
        response = browser.open(request, timeout=10)
    except urllib.error.HTTPError as error:
        response = error
    for header in response.headers.get_all("Set-Cookie") or []:
        assert "Secure" in header and "HttpOnly" in header, "A cookie is not protected"
        cookies.update({k: v.value for k, v in SimpleCookie(header).items()})
    return response.status, response.read().decode()


for _ in range(100):
    try:
        status, page = visit("/login")
        break
    except OSError:
        time.sleep(.3)
else:
    raise SystemExit("The hosted copy did not start")
assert status == 200 and DEMO_EMAIL not in page
token = re.search(r'name="_csrf" value="([0-9a-f]+)"', page).group(1)
assert visit("/page/routine")[0] == 302, "Records are visible without signing in"
assert visit("/login", {"email": DEMO_EMAIL, "password": DEMO_PASSWORD, "_csrf": token})[0] == 302
status, page = visit("/page/routine")
assert status == 200 and "Morning walk" in page, "The imported records are missing"
print("Hosted copy check passed")
