"""Running the app for other people: health, error log, request limits and policy pages."""
import os
import secrets
import time
import traceback
from collections import defaultdict, deque
from threading import Lock

from flask import g, jsonify, render_template, request

SLOW_SECONDS = 2
# (requests, seconds) for each account, counted separately by every worker process.
WRITE_LIMIT = (600, 60)
HEAVY_LIMIT = (30, 3600)
HEAVY_ENDPOINTS = ("backup", "restore", "export", "export_finances_csv")


class RequestLimit:
    def __init__(self):
        self.seen, self.lock = defaultdict(deque), Lock()

    def reached(self, key, limit, now=None):
        count, seconds = limit
        now = time.monotonic() if now is None else now
        with self.lock:
            if len(self.seen) > 10000:  # Forget accounts that have gone quiet.
                self.seen = defaultdict(deque, {k: v for k, v in self.seen.items() if v and v[-1] > now - 3600})
            times = self.seen[key]
            while times and times[0] <= now - seconds:
                times.popleft()
            if len(times) >= count:
                return True
            times.append(now)
            return False


def register_operations(app, db):
    env = os.environ
    app.config.update(OPERATOR=env.get("MYLIFE_OPERATOR", ""), CONTACT=env.get("MYLIFE_CONTACT", ""),
                      POLICY_DATE=env.get("MYLIFE_POLICY_DATE", ""))
    limits = app.extensions["request_limits"] = RequestLimit()

    def describe():
        # The route pattern, not the address, because searches can hold private words.
        rule = request.url_rule.rule if request.url_rule else "unknown address"
        return f"ref={g.get('reference', '-')} {request.method} {rule} account={g.get('user_id') or '-'}"

    @app.before_request
    def begin():
        g.started = time.monotonic()
        g.reference = secrets.token_hex(4)
        if not g.get("user_id"):
            return None
        if request.endpoint in HEAVY_ENDPOINTS:
            limited = limits.reached(("heavy", g.user_id), HEAVY_LIMIT)
        else:
            limited = request.method == "POST" and limits.reached(("write", g.user_id), WRITE_LIMIT)
        if limited:
            app.logger.warning("Request limit reached: %s", describe())
            return jsonify(error="Too many requests. Wait a little and try again."), 429
        return None

    @app.after_request
    def finish(response):
        seconds = time.monotonic() - g.get("started", time.monotonic())
        if seconds > SLOW_SECONDS:
            app.logger.warning("Slow request: %s seconds=%.1f", describe(), seconds)
        return response

    def log_exception(info):
        kind, error, trace = info
        # An error message can repeat what someone typed, so a hosted copy leaves it out.
        message = "" if app.config["SECURE_COOKIES"] else f": {error}"
        app.logger.error("Request failed: %s\n%s%s%s", describe(), "".join(traceback.format_tb(trace)),
                         kind.__name__, message)
    app.log_exception = log_exception

    @app.get("/health/ready")
    def ready():
        """For uptime monitors: is the database answering?"""
        try:
            with db.engine.connect() as connection:
                connection.execute(db.text("SELECT version FROM schema_version WHERE id=1")).one()
            status = 200
        except Exception as error:
            app.logger.error("Database check failed: %s", type(error).__name__)
            status = 503
        response = jsonify(database="ok" if status == 200 else "unavailable")
        response.headers["Cache-Control"] = "no-store"
        return response, status

    @app.get("/privacy")
    def privacy():
        return render_template("privacy.html")

    @app.get("/terms")
    def terms():
        return render_template("terms.html")

