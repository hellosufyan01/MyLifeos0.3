"""Waiting in browser checks. Playwright's own wait uses eval, which the pages do not allow."""
import time

from playwright.sync_api import Error


def wait_until(page, expression, seconds=30):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if page.evaluate(expression):
                return
        except Error as error:
            if "context was destroyed" not in str(error) and "navigat" not in str(error):
                raise
        page.wait_for_timeout(50)
    raise AssertionError("Still not true: " + expression)
