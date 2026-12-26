"""Running the app for other people: health, error log, request limits and policy pages."""
import os
import secrets
import time
import traceback
from collections import defaultdict, deque
from threading import Lock

from flask import g, jsonify, render_template, request
from sqlalchemy import Text, cast, func, literal, select

SLOW_SECONDS = 2
# (requests, seconds) for each account, counted separately by every worker process.
WRITE_LIMIT = (600, 60)
HEAVY_LIMIT = (30, 3600)
HEAVY_ENDPOINTS = ("backup", "restore", "export", "export_finances_csv")


# A full account can still delete, restore, sign out and change its password.
ALWAYS_ALLOWED = ("delete", "restore", "logout", "api_logout", "api_refresh", "change_password", "delete_account",
                  "api_resend_confirmation", "confirm_email", "login", "register", "forgot_password", "reset_password")
ROW_BYTES = 150  # What a row costs besides its text, roughly.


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


class AccountSize:
    """Roughly how much each account stores, so that one cannot fill the database.

    Counted in the database now and then. Requests in between are added by their size.
    """
    FRESH, RECHECK = 300, 10

    def __init__(self, app, db):
        self.app, self.db, self.known, self.lock = app, db, {}, Lock()

    def limit(self):
        return self.app.config["ACCOUNT_MB"] * 1024 * 1024

    def measure(self, user_id):
        total = 0
        with self.db.engine.connect() as connection:
            for table in self.db.metadata.sorted_tables:
                if "user_id" not in table.c:
                    continue
                size = literal(ROW_BYTES)
                for column in table.c:
                    if isinstance(column.type, self.db.String):
                        size = size + func.coalesce(func.length(cast(column, Text)), 0)
                total += int(connection.execute(select(func.sum(size)).where(table.c.user_id == user_id)).scalar() or 0)
        return total

    def full(self, user_id, added):
        """Add a request to the account. True when there is no room for it."""
        if not self.limit():
            return False
        now = time.monotonic()
        with self.lock:
            when, size = self.known.get(user_id, (None, 0))
        age = None if when is None else now - when
        if age is None or age > self.FRESH or (size + added > self.limit() and age > self.RECHECK):
            when, size = now, self.measure(user_id)
        fits = size + added <= self.limit()
        with self.lock:
            if len(self.known) > 10000:
                self.known.clear()
            self.known[user_id] = (when, size + added if fits else size)
        return not fits

    def too_large(self, data):
        """Whether records read from a backup are over the limit."""
        size = sum(ROW_BYTES + sum(len(value) for value in row.values() if isinstance(value, str))
                   for rows in data.values() for row in rows)
        return bool(self.limit()) and size > self.limit()

    def forget(self, user_id):
        with self.lock:
            self.known.pop(user_id, None)


def is_delete():
    body = request.get_json(silent=True)
    return ((isinstance(body, dict) and body.get("delete") is True) or request.form.get("action") == "delete"
            or (request.view_args or {}).get("action") == "delete")


def register_operations(app, db):
    env = os.environ
    app.config.update(OPERATOR=env.get("MYLIFE_OPERATOR", ""), CONTACT=env.get("MYLIFE_CONTACT", ""),
                      POLICY_DATE=env.get("MYLIFE_POLICY_DATE", ""),
                      ACCOUNT_MB=int(env.get("MYLIFE_ACCOUNT_MB", "20" if env.get("MYLIFE_ENV") == "production" else "0")))
    sizes = app.extensions["account_size"] = AccountSize(app, db)
    forwarded = set()
    limits = app.extensions["request_limits"] = RequestLimit()

    def describe():
        # The route pattern, not the address, because searches can hold private words.
        rule = request.url_rule.rule if request.url_rule else "unknown address"
        return f"ref={g.get('reference', '-')} {request.method} {rule} account={g.get('user_id') or '-'}"

    @app.before_request
    def begin():
        g.started = time.monotonic()
        g.reference = secrets.token_hex(4)
        count = len([part for part in request.headers.get("X-Forwarded-For", "").split(",") if part.strip()])
        if count and count not in forwarded and len(forwarded) < 5:
            # Only the number: it shows the owner whether the proxy setting is right.
            forwarded.add(count)
            app.logger.warning("Proxy check: a request came through %d proxies, MYLIFE_TRUSTED_PROXIES is %d.",
                               count, app.config["TRUSTED_PROXIES"])
        if not g.get("user_id"):
            return None
        if request.endpoint in HEAVY_ENDPOINTS:
            limited = limits.reached(("heavy", g.user_id), HEAVY_LIMIT)
        else:
            limited = request.method == "POST" and limits.reached(("write", g.user_id), WRITE_LIMIT)
        if limited:
            app.logger.warning("Request limit reached: %s", describe())
            return jsonify(error="Too many requests. Wait a little and try again."), 429
        if (request.method == "POST" and request.endpoint not in ALWAYS_ALLOWED and not is_delete()
                and sizes.full(g.user_id, (request.content_length or 0) + ROW_BYTES)):
            app.logger.warning("Account is full: %s", describe())
            return jsonify(error="Your account has no room left. Delete some records, then try again."), 400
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

