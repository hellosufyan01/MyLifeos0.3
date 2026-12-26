"""Accounts, server-side sessions, CSRF protection, rate limits and password reset.

Session and reset tokens are random values. Only their SHA-256 digests are
stored, so a database copy cannot be replayed as a login.
"""
import hashlib
import hmac
import os
import re
import secrets
import smtplib
import ssl
import threading
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from urllib.parse import urlsplit

import click
from flask import abort, g, jsonify, redirect, render_template, request, url_for
from sqlalchemy import and_, delete, func, insert, or_, select, update
from werkzeug.security import check_password_hash, generate_password_hash

SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
# Deny by default: every endpoint not listed here needs a session.
OPEN_ENDPOINTS = ("static", "service_worker", "health", "ready", "privacy", "terms")
PUBLIC_ENDPOINTS = ("login", "register", "forgot_password", "reset_password", "api_login", "api_register",
                    "confirm_email")
PAGE_ENDPOINTS = ("dashboard", "page", "planner_home", "planning_calendar", "reports")
# All that a new account can use until its email address is confirmed.
UNCONFIRMED_ENDPOINTS = ("logout", "api_logout", "api_me", "api_refresh", "api_resend_confirmation", "delete_account")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ROTATION_GRACE = timedelta(seconds=60)
PASSWORD_MIN, PASSWORD_MAX = 10, 128


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def digest(value):
    return hashlib.sha256(value.encode("utf-8", "surrogatepass")).hexdigest()


def clean_text(value, controls=False):
    """The text, or "" when it holds what cannot be stored: broken Unicode, or control characters."""
    if not isinstance(value, str) or any(0xD800 <= ord(char) <= 0xDFFF or (ord(char) < 32 and not controls)
                                         for char in value.strip()):
        return ""
    return value


def normalize_email(value):
    email = clean_text(value).strip().lower()
    if len(email) > 254 or not EMAIL.match(email):
        raise ValueError("Enter a valid email address.")
    return email


def check_new_password(password, email):
    if not isinstance(password, str) or not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        raise ValueError(f"Use a password of {PASSWORD_MIN} to {PASSWORD_MAX} characters.")
    if not clean_text(password, controls=True):
        raise ValueError("Use ordinary letters, numbers and symbols in your password.")
    if password.strip().lower() == email or not password.strip():
        raise ValueError("Choose a password that is harder to guess.")


def safe_next(target):
    """Only allow redirects to a path on this site."""
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return "/"
    if any(ord(char) < 32 for char in target):
        return "/"
    parts = urlsplit(target)
    return "/" if parts.scheme or parts.netloc else target


def send_mail(to, subject, body, config):
    """Send one plain-text email, always encrypted. Raises OSError or SMTPException."""
    message = EmailMessage()
    message["Subject"], message["From"], message["To"] = subject, config["SMTP_FROM"], to
    message.set_content(body)
    context = ssl.create_default_context()
    if config["SMTP_PORT"] == 465:  # This port is encrypted from the first byte.
        connection = smtplib.SMTP_SSL(config["SMTP_HOST"], 465, timeout=15, context=context)
    else:
        connection = smtplib.SMTP(config["SMTP_HOST"], config["SMTP_PORT"], timeout=15)
    with connection as server:
        if config["SMTP_PORT"] != 465:
            server.starttls(context=context)
        if config["SMTP_USER"]:
            server.login(config["SMTP_USER"], config["SMTP_PASSWORD"])
        server.send_message(message)


def define_models(db):
    class User(db.Model):
        __tablename__ = "users"
        # A deleted account's id must never be given to someone else.
        __table_args__ = {"sqlite_autoincrement": True}
        id = db.Column(db.Integer, primary_key=True)
        email = db.Column(db.String(254), unique=True, nullable=False)
        password_hash = db.Column(db.String(255), nullable=False)
        created = db.Column(db.DateTime, default=utcnow, nullable=False)
        # Set for everyone who registers. It only holds an account back while the
        # server can send email. Accounts from before this column are not marked.
        awaiting_email = db.Column(db.Boolean, default=False, server_default=db.false(), nullable=False)

    class AuthSession(db.Model):
        __tablename__ = "auth_sessions"
        id = db.Column(db.Integer, primary_key=True)
        user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
        kind = db.Column(db.String(10), nullable=False)
        token_hash = db.Column(db.String(64), unique=True, nullable=False)
        previous_hash = db.Column(db.String(64), index=True)
        csrf = db.Column(db.String(64), nullable=False)
        created = db.Column(db.DateTime, nullable=False)
        last_seen = db.Column(db.DateTime, nullable=False)
        rotated_at = db.Column(db.DateTime, nullable=False)
        expires_at = db.Column(db.DateTime, nullable=False)

    class PasswordReset(db.Model):
        __tablename__ = "password_resets"
        id = db.Column(db.Integer, primary_key=True)
        user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
        token_hash = db.Column(db.String(64), unique=True, nullable=False)
        expires_at = db.Column(db.DateTime, nullable=False)
        used_at = db.Column(db.DateTime)

    class EmailConfirmation(db.Model):
        __tablename__ = "email_confirmations"
        id = db.Column(db.Integer, primary_key=True)
        user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
        token_hash = db.Column(db.String(64), unique=True, nullable=False)
        expires_at = db.Column(db.DateTime, nullable=False)

    class AuthAttempt(db.Model):
        __tablename__ = "auth_attempts"
        id = db.Column(db.Integer, primary_key=True)
        bucket = db.Column(db.String(100), nullable=False, index=True)
        created = db.Column(db.DateTime, nullable=False, index=True)

    return User, AuthSession, PasswordReset, EmailConfirmation, AuthAttempt


def configure(app):
    env = os.environ
    app.config.update(
        SECURE_COOKIES=env.get("MYLIFE_ENV") == "production" or env.get("MYLIFE_SECURE_COOKIES") == "1",
        ALLOW_REGISTRATION=env.get("MYLIFE_ALLOW_REGISTRATION", "1") != "0",
        MAX_ACCOUNTS=int(env.get("MYLIFE_MAX_ACCOUNTS", "0")),
        SESSION_IDLE=timedelta(minutes=int(env.get("MYLIFE_SESSION_IDLE_MINUTES", "10080"))),
        SESSION_LIFETIME=timedelta(days=int(env.get("MYLIFE_SESSION_DAYS", "30"))),
        SESSION_ROTATE=timedelta(hours=24),
        RESET_LIFETIME=timedelta(minutes=30),
        CONFIRM_LIFETIME=timedelta(hours=24),
        BASE_URL=env.get("MYLIFE_BASE_URL", "").rstrip("/"),
        # Set only by the demo launcher: "EMAIL PASSWORD" of the made-up account.
        DEMO_LOGIN=env.get("MYLIFE_DEMO_LOGIN", "").split(),
        SMTP_HOST=env.get("MYLIFE_SMTP_HOST", ""),
        SMTP_PORT=int(env.get("MYLIFE_SMTP_PORT", "587")),
        SMTP_USER=env.get("MYLIFE_SMTP_USER", ""),
        SMTP_PASSWORD=env.get("MYLIFE_SMTP_PASSWORD", ""),
        SMTP_FROM=env.get("MYLIFE_SMTP_FROM", ""),
    )


def register_auth(app, db, on_user_created, erase_rows, erase_files):
    configure(app)
    User, AuthSession, PasswordReset, EmailConfirmation, AuthAttempt = define_models(db)
    users, sessions = User.__table__, AuthSession.__table__
    resets, attempts = PasswordReset.__table__, AuthAttempt.__table__
    confirmations = EmailConfirmation.__table__
    # Used so a missing account costs the same time as a wrong password.
    dummy_hash = generate_password_hash(secrets.token_urlsafe(32))

    # ---- cookies -------------------------------------------------------
    def secure():
        return app.config["SECURE_COOKIES"] or request.is_secure

    def cookie_name(base):
        # Browsers share cookies between ports, so the demo needs its own names
        # to leave the user's own copy signed in.
        return ("__Host-" if secure() else "") + base + ("_demo" if app.config["DEMO_LOGIN"] else "")

    def set_cookie(response, base, value, max_age):
        response.set_cookie(cookie_name(base), value, max_age=max_age, path="/",
                            secure=secure(), httponly=True, samesite="Lax")

    def clear_cookie(response, base):
        response.delete_cookie(cookie_name(base), path="/", secure=secure(), httponly=True, samesite="Lax")

    # ---- sessions ------------------------------------------------------
    def create_session(connection, user_id, kind):
        token, now = secrets.token_urlsafe(32), utcnow()
        lifetime = app.config["SESSION_LIFETIME"]
        connection.execute(delete(sessions).where(sessions.c.expires_at <= now))
        connection.execute(insert(sessions).values(
            user_id=user_id, kind=kind, token_hash=digest(token), csrf=secrets.token_hex(32),
            created=now, last_seen=now, rotated_at=now, expires_at=now + lifetime))
        return token, now + lifetime

    def load_session(token, kind):
        if not token or len(token) > 200:
            return None
        token_hash, now = digest(token), utcnow()
        background = request.headers.get("X-Background") == "1"
        query = (select(sessions, users.c.email, users.c.awaiting_email)
                 .join(users, users.c.id == sessions.c.user_id)
                 .where(sessions.c.kind == kind,
                        or_(sessions.c.token_hash == token_hash,
                            and_(sessions.c.previous_hash == token_hash,
                                 sessions.c.rotated_at > now - ROTATION_GRACE))))
        with db.engine.begin() as connection:
            row = connection.execute(query).mappings().first()
            if not row:
                return None
            if row["expires_at"] <= now or row["last_seen"] <= now - app.config["SESSION_IDLE"]:
                connection.execute(delete(sessions).where(sessions.c.id == row["id"]))
                return None
            # Automatic polling must not keep an abandoned tab signed in forever.
            if not background and now - row["last_seen"] > timedelta(seconds=60):
                connection.execute(update(sessions).where(sessions.c.id == row["id"]).values(last_seen=now))
            # A sign-in form replaces this session, so it is not renewed there.
            if (kind == "web" and not background and request.endpoint not in PUBLIC_ENDPOINTS and row["token_hash"] == token_hash
                    and now - row["rotated_at"] > app.config["SESSION_ROTATE"]):
                fresh = secrets.token_urlsafe(32)
                changed = connection.execute(
                    update(sessions).where(sessions.c.id == row["id"], sessions.c.token_hash == token_hash)
                    .values(token_hash=digest(fresh), previous_hash=token_hash, rotated_at=now))
                if changed.rowcount == 1:
                    g.fresh_token = (fresh, int((row["expires_at"] - now).total_seconds()))
        return dict(row)

    def bearer_token():
        header = request.headers.get("Authorization", "")
        return header[7:].strip() if header.startswith("Bearer ") else None

    def refuse(status, message, **details):
        response = jsonify(error=message, **details)
        response.status_code = status
        return response

    def waiting_for_email():
        # Without working email nobody could confirm, so nobody is held back.
        return bool(g.auth and g.auth["awaiting_email"] and mail_ready())

    @app.before_request
    def authenticate():
        g.user_id, g.auth = None, None
        endpoint = request.endpoint
        if endpoint is None or endpoint in OPEN_ENDPOINTS:
            return None
        bearer = bearer_token()
        if bearer is not None:
            # Token clients are limited to the JSON API and never fall back to cookies.
            auth = load_session(bearer, "mobile") if request.path.startswith("/api/") else None
        else:
            auth = load_session(request.cookies.get(cookie_name("mylife_session")), "web")
        if auth:
            g.user_id, g.auth = auth["user_id"], auth
        if endpoint in PUBLIC_ENDPOINTS:
            return None
        if not auth:
            if endpoint in PAGE_ENDPOINTS and request.method in SAFE_METHODS:
                return redirect(url_for("login", next=request.full_path.rstrip("?")))
            return refuse(401, "Sign in to continue.")
        if bearer is None and request.method not in SAFE_METHODS:
            supplied = request.headers.get("X-CSRF-Token") or request.form.get("_csrf", "")
            if not hmac.compare_digest(supplied.encode(), auth["csrf"].encode()):
                return refuse(403, "Your page is out of date. Reload and try again.")
        if waiting_for_email() and endpoint not in UNCONFIRMED_ENDPOINTS:
            if endpoint in PAGE_ENDPOINTS and request.method in SAFE_METHODS:
                return redirect(url_for("confirm_email"))
            return refuse(403, "Open the link we emailed you to confirm your address first.", confirm_email=True)
        return None

    @app.after_request
    def protect(response):
        fresh = g.get("fresh_token")
        if fresh:
            set_cookie(response, "mylife_session", fresh[0], fresh[1])
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Content-Security-Policy",
                                    "script-src 'self'; frame-ancestors 'none'; base-uri 'self'; "
                                    "object-src 'none'; form-action 'self'")
        if secure():
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        if request.endpoint not in OPEN_ENDPOINTS:
            response.headers["Cache-Control"] = "no-store"
        return response

    # ---- rate limiting -------------------------------------------------
    def client_address():
        return request.remote_addr or "unknown"

    def throttled(*rules):
        """Count this attempt against each (name, key, limit, window) rule.

        Counts live in the database so every worker process shares them. Each
        bucket is counted under a lock, so a parallel burst cannot slip past.
        """
        now, exceeded = utcnow(), False
        with db.engine.begin() as connection:
            connection.execute(delete(attempts).where(attempts.c.created < now - timedelta(days=1)))
        for name, key, limit, window in rules:
            bucket = name + ":" + digest(key)
            with db.engine.begin() as connection:
                if db.engine.dialect.name == "postgresql":
                    connection.execute(select(func.pg_advisory_xact_lock(func.hashtext(bucket))))
                # On SQLite this insert takes the write lock before the count.
                connection.execute(insert(attempts).values(bucket=bucket, created=now))
                count = connection.execute(select(func.count()).select_from(attempts).where(
                    attempts.c.bucket == bucket, attempts.c.created > now - window)).scalar()
            exceeded = exceeded or count > limit
        return exceeded

    def forget_attempt(name, key, only_latest=True):
        bucket = name + ":" + digest(key)
        with db.engine.begin() as connection:
            target = attempts.c.bucket == bucket
            if only_latest:
                target = attempts.c.id == select(func.max(attempts.c.id)).where(target).scalar_subquery()
            connection.execute(delete(attempts).where(target))

    quarter, hour = timedelta(minutes=15), timedelta(hours=1)

    # ---- account operations -------------------------------------------
    def create_user(email, password, awaiting_email=False):
        email = normalize_email(email)
        check_new_password(password, email)
        hashed = generate_password_hash(password)
        with db.engine.begin() as connection:
            if connection.execute(select(users.c.id).where(users.c.email == email)).first():
                raise ValueError("An account with that email already exists.")
            result = connection.execute(insert(users).values(
                email=email, password_hash=hashed, created=utcnow(), awaiting_email=awaiting_email))
            user_id = result.inserted_primary_key[0]
            on_user_created(connection, user_id)
        return user_id

    def find_user(email):
        with db.engine.connect() as connection:
            return connection.execute(select(users).where(users.c.email == email)).mappings().first()

    def verify_login(email, password):
        """Return (user, error message, status)."""
        email, password = clean_text(email).strip().lower()[:254], clean_text(password, controls=True)
        pair = email + "|" + client_address()
        if throttled(("login-pair", pair, 5, quarter), ("login-ip", client_address(), 30, quarter),
                     ("login-email", email, 100, hour)):
            return None, "Too many attempts. Wait 15 minutes and try again.", 429
        user = find_user(email)
        matches = check_password_hash(user["password_hash"] if user else dummy_hash, password[:PASSWORD_MAX + 1])
        if not user or not matches:
            return None, "Email or password is incorrect.", 401
        # Successful sign-ins do not count against an address shared by many people.
        forget_attempt("login-pair", pair, only_latest=False)
        forget_attempt("login-ip", client_address())
        forget_attempt("login-email", email)
        return user, None, 200

    def register_account(email, password):
        """Return (user_id, error message, status)."""
        if not app.config["ALLOW_REGISTRATION"]:
            return None, "Registration is turned off on this server.", 403
        if app.config["MAX_ACCOUNTS"]:
            with db.engine.connect() as connection:
                if connection.execute(select(func.count()).select_from(users)).scalar() >= app.config["MAX_ACCOUNTS"]:
                    return None, "This server is not accepting more accounts.", 403
        if throttled(("register-ip", client_address(), 10, hour)):
            return None, "Too many attempts. Try again later.", 429
        try:
            user_id = create_user(email, password, awaiting_email=True)
            if mail_ready():
                email_confirmation(user_id, normalize_email(email))
            return user_id, None, 200
        except ValueError as exc:
            return None, str(exc), 400
        except db.exc.IntegrityError:
            return None, "An account with that email already exists.", 400

    def create_reset_token(user_id):
        token = secrets.token_urlsafe(32)
        with db.engine.begin() as connection:
            connection.execute(delete(resets).where(resets.c.user_id == user_id))
            connection.execute(insert(resets).values(
                user_id=user_id, token_hash=digest(token), expires_at=utcnow() + app.config["RESET_LIFETIME"]))
        return token

    def email_confirmation(user_id, email):
        """Email a new link. Returns False when too many were asked for."""
        if throttled(("confirm-email", str(user_id), 4, hour)):
            return False
        token, now = secrets.token_urlsafe(32), utcnow()
        with db.engine.begin() as connection:
            # Earlier links keep working: a slow first email may arrive last.
            connection.execute(delete(confirmations).where(confirmations.c.expires_at <= now))
            connection.execute(insert(confirmations).values(
                user_id=user_id, token_hash=digest(token), expires_at=now + app.config["CONFIRM_LIFETIME"]))
        send_later("send_confirmation_mail", email, app.config["BASE_URL"] + "/confirm-email#" + token)
        return True

    def confirm_address(token, password):
        """Confirm the address behind a link. Returns (error message, status).

        The link shows that someone reads the mailbox. The password, or a session
        of that same account, shows that they are the person who registered.
        """
        with db.engine.connect() as connection:
            owner = connection.execute(
                select(users.c.id, users.c.email).join(confirmations, users.c.id == confirmations.c.user_id)
                .where(confirmations.c.token_hash == digest(token),
                       confirmations.c.expires_at > utcnow())).mappings().first()
        if not owner:
            return "This link is invalid, was already used or has expired.", 400
        if not g.auth or g.auth["user_id"] != owner["id"]:
            _, error, status = verify_login(owner["email"], password)
            if error:
                return (error if status == 429 else "That is not the password of this account."), status
        with db.engine.begin() as connection:
            address_confirmed(connection, owner["id"])
        return None, 200

    def link_waiting(user_id):
        with db.engine.connect() as connection:
            return connection.execute(select(confirmations.c.id).where(
                confirmations.c.user_id == user_id, confirmations.c.expires_at > utcnow())).first() is not None

    def address_confirmed(connection, user_id):
        connection.execute(update(users).where(users.c.id == user_id).values(awaiting_email=False))
        connection.execute(delete(confirmations).where(confirmations.c.user_id == user_id))

    def consume_reset_token(token, password):
        now = utcnow()
        with db.engine.begin() as connection:
            row = connection.execute(
                select(resets.c.id, resets.c.user_id, users.c.email)
                .join(users, users.c.id == resets.c.user_id)
                .where(resets.c.token_hash == digest(token), resets.c.used_at.is_(None),
                       resets.c.expires_at > now)).mappings().first()
            if not row:
                raise ValueError("This reset link is invalid or has expired.")
            check_new_password(password, row["email"])
            used = connection.execute(update(resets).where(resets.c.id == row["id"], resets.c.used_at.is_(None))
                                      .values(used_at=now))
            if used.rowcount != 1:
                raise ValueError("This reset link is invalid or has expired.")
            connection.execute(update(users).where(users.c.id == row["user_id"])
                               .values(password_hash=generate_password_hash(password)))
            connection.execute(delete(sessions).where(sessions.c.user_id == row["user_id"]))
            # The reset link went to the same address.
            address_confirmed(connection, row["user_id"])

    def mail_ready():
        return bool(app.config["SMTP_HOST"] and app.config["SMTP_FROM"] and app.config["BASE_URL"])

    def reset_url(token):
        # Built from configuration, never from the request Host header. The token
        # sits in the fragment so it is not written to web server logs.
        return (app.config["BASE_URL"] or "http://127.0.0.1:5052") + "/reset-password#" + token

    def send_reset_mail(email, link, config):
        try:
            send_mail(email, "Reset your MyLife OS password",
                      "Use this link within 30 minutes to choose a new password:\n\n" + link +
                      "\n\nIf you did not ask for this, you can ignore this email.", config)
        except (OSError, smtplib.SMTPException):
            app.logger.error("Password reset email could not be sent.")

    def send_confirmation_mail(email, link, config):
        try:
            send_mail(email, "Confirm your email for MyLife OS",
                      "Someone created a MyLife OS account with this address. If it was you, open this link "
                      "within 24 hours to confirm it:\n\n" + link +
                      "\n\nIf it was not you, do not open the link. You can ignore this email.", config)
        except (OSError, smtplib.SMTPException):
            app.logger.error("Confirmation email could not be sent.")

    app.extensions.update(send_reset_mail=send_reset_mail, send_confirmation_mail=send_confirmation_mail)

    def send_later(sender, email, link):
        # Off the request thread, so a slow mail server does not hold up the page
        # and the response time does not reveal which accounts exist.
        threading.Thread(target=app.extensions[sender], args=(email, link, dict(app.config)), daemon=True).start()

    # ---- browser pages -------------------------------------------------
    def form_page(template, status=200, **context):
        """Render a signed-out form protected by a double-submit CSRF token."""
        token = request.cookies.get(cookie_name("mylife_form")) or secrets.token_hex(32)
        response = app.make_response((render_template(template, form_token=token, **context), status))
        set_cookie(response, "mylife_form", token, 3600)
        return response

    def check_form_token():
        cookie = request.cookies.get(cookie_name("mylife_form"), "")
        supplied = request.form.get("_csrf", "")
        if not cookie or not hmac.compare_digest(cookie.encode(), supplied.encode()):
            abort(403, "Your page is out of date. Reload and try again.")

    def signed_in(user_id, target):
        with db.engine.begin() as connection:
            if g.auth:
                connection.execute(delete(sessions).where(sessions.c.id == g.auth["id"]))
            token, _ = create_session(connection, user_id, "web")
        response = redirect(target)
        set_cookie(response, "mylife_session", token, int(app.config["SESSION_LIFETIME"].total_seconds()))
        clear_cookie(response, "mylife_form")
        return response

    @app.route("/login", methods=["GET", "POST"])
    def login():
        target = safe_next(request.args.get("next", ""))
        context = dict(next_path=target, allow_registration=app.config["ALLOW_REGISTRATION"],
                       demo_login=app.config["DEMO_LOGIN"])
        if request.method == "GET":
            return redirect(target) if g.user_id else form_page("login.html", **context)
        check_form_token()
        user, error, status = verify_login(request.form.get("email"), request.form.get("password"))
        if error:
            return form_page("login.html", status, error=error, email=request.form.get("email", ""), **context)
        return signed_in(user["id"], target)

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if not app.config["ALLOW_REGISTRATION"]:
            abort(403, "Registration is turned off on this server.")
        if request.method == "GET":
            return redirect("/") if g.user_id else form_page("register.html")
        check_form_token()
        email, password = request.form.get("email", ""), request.form.get("password", "")
        if password != request.form.get("confirm", ""):
            return form_page("register.html", 400, error="The passwords do not match.", email=email)
        user_id, error, status = register_account(email, password)
        if error:
            return form_page("register.html", status, error=error, email=email)
        return signed_in(user_id, "/")

    @app.post("/logout")
    def logout():
        with db.engine.begin() as connection:
            if request.form.get("everywhere"):
                connection.execute(delete(sessions).where(sessions.c.user_id == g.user_id))
            else:
                connection.execute(delete(sessions).where(sessions.c.id == g.auth["id"]))
        g.pop("fresh_token", None)
        response = redirect(url_for("login"))
        clear_cookie(response, "mylife_session")
        return response

    @app.route("/forgot-password", methods=["GET", "POST"])
    def forgot_password():
        if request.method == "GET":
            return form_page("forgot.html", mail_ready=mail_ready())
        check_form_token()
        email = request.form.get("email", "").strip().lower()[:254]
        if throttled(("forgot-ip", client_address(), 10, hour), ("forgot-email", email, 3, hour)):
            return form_page("forgot.html", 429, mail_ready=mail_ready(),
                             error="Too many attempts. Try again later.")
        user = find_user(email) if mail_ready() else None
        if user:
            send_later("send_reset_mail", user["email"], reset_url(create_reset_token(user["id"])))
        # The same answer whether or not the account exists.
        return form_page("forgot.html", mail_ready=mail_ready(), sent=True)

    @app.route("/reset-password", methods=["GET", "POST"])
    def reset_password():
        if request.method == "GET":
            return form_page("reset.html")
        check_form_token()
        token = request.form.get("token", "")[:200]
        password = request.form.get("password", "")
        if throttled(("reset-ip", client_address(), 10, quarter)):
            return form_page("reset.html", 429, token=token, error="Too many attempts. Try again later.")
        try:
            if password != request.form.get("confirm", ""):
                raise ValueError("The passwords do not match.")
            consume_reset_token(token, password)
        except ValueError as exc:
            return form_page("reset.html", 400, token=token, error=str(exc))
        response = form_page("reset.html", done=True)
        clear_cookie(response, "mylife_session")
        return response

    @app.route("/confirm-email", methods=["GET", "POST"])
    def confirm_email():
        """Confirm with the emailed link, or ask for the link again."""
        waiting = waiting_for_email()
        page = dict(email=g.auth["email"] if waiting else "", signed_in=bool(g.auth),
                    was_sent=waiting and link_waiting(g.user_id))
        if request.method == "GET":
            return form_page("confirm.html", **page)
        check_form_token()
        if request.form.get("resend"):
            if not waiting:
                return redirect("/")
            if not email_confirmation(g.user_id, g.auth["email"]):
                return form_page("confirm.html", 429, error="Too many attempts. Try again in an hour.", **page)
            return form_page("confirm.html", sent=True, **page)
        if throttled(("confirm-ip", client_address(), 20, quarter)):
            return form_page("confirm.html", 429, error="Too many attempts. Try again later.", **page)
        token = request.form.get("token", "")[:200]
        error, status = confirm_address(token, request.form.get("password", ""))
        if error:
            # Keep the link in the form when only the password was wrong.
            return form_page("confirm.html", status, error=error, token=token if status != 400 else "", **page)
        return form_page("confirm.html", done=True, signed_in=bool(g.auth))

    # ---- token API for the mobile client -------------------------------
    def json_body():
        data = request.get_json(silent=True)
        return data if isinstance(data, dict) else {}

    def issue_token(user_id, email):
        with db.engine.begin() as connection:
            token, expires = create_session(connection, user_id, "mobile")
        return jsonify(token=token, email=email, expires_at=expires.isoformat() + "Z",
                       confirm_email=bool(find_user(email)["awaiting_email"] and mail_ready()))

    @app.post("/api/v1/auth/login")
    def api_login():
        data = json_body()
        user, error, status = verify_login(data.get("email"), data.get("password"))
        return refuse(status, error) if error else issue_token(user["id"], user["email"])

    @app.post("/api/v1/auth/register")
    def api_register():
        data = json_body()
        user_id, error, status = register_account(data.get("email"), data.get("password"))
        return refuse(status, error) if error else issue_token(user_id, normalize_email(data["email"]))

    @app.get("/api/v1/auth/me")
    def api_me():
        return jsonify(email=g.auth["email"], expires_at=g.auth["expires_at"].isoformat() + "Z",
                       confirm_email=waiting_for_email())

    @app.post("/api/v1/auth/resend-confirmation")
    def api_resend_confirmation():
        if waiting_for_email() and not email_confirmation(g.user_id, g.auth["email"]):
            return refuse(429, "Too many attempts. Try again in an hour.")
        return jsonify(ok=True)

    @app.post("/api/v1/auth/logout")
    def api_logout():
        with db.engine.begin() as connection:
            connection.execute(delete(sessions).where(sessions.c.id == g.auth["id"]))
        return jsonify(ok=True)

    @app.post("/api/v1/auth/refresh")
    def api_refresh():
        """Replace the token. The original absolute expiry is kept."""
        if g.auth["kind"] != "mobile":
            return refuse(400, "Only app tokens can be refreshed here.")
        # A replaced token is tolerated briefly for requests in flight, but it
        # must not be able to obtain a new one.
        if digest(bearer_token()) != g.auth["token_hash"]:
            return refuse(409, "The session was already renewed.")
        token, now = secrets.token_urlsafe(32), utcnow()
        with db.engine.begin() as connection:
            changed = connection.execute(
                update(sessions).where(sessions.c.id == g.auth["id"], sessions.c.token_hash == g.auth["token_hash"])
                .values(token_hash=digest(token), previous_hash=g.auth["token_hash"], rotated_at=now))
        if changed.rowcount != 1:
            return refuse(409, "The session was already renewed.")
        return jsonify(token=token, email=g.auth["email"], expires_at=g.auth["expires_at"].isoformat() + "Z")

    # ---- managing your own account (web pages and the mobile client) ----
    def confirmed_password(data):
        """Ask for the password again. Returns an error response, or None."""
        key, password = str(g.user_id), data.get("current")
        if throttled(("confirm-password", key, 5, quarter)):
            return refuse(429, "Too many attempts. Wait 15 minutes and try again.")
        user = find_user(g.auth["email"])
        if (not user or not clean_text(password, controls=True)
                or not check_password_hash(user["password_hash"], password[:PASSWORD_MAX + 1])):
            # Not 401: clients treat that as an expired session and sign out.
            return refuse(400, "Your current password is incorrect.")
        forget_attempt("confirm-password", key, only_latest=False)
        return None

    @app.post("/api/v1/auth/password")
    def change_password():
        data = json_body() or request.form
        error = confirmed_password(data)
        if error:
            return error
        password = data.get("password")
        try:
            check_new_password(password, g.auth["email"])
            if password != data.get("confirm", password):
                raise ValueError("The passwords do not match.")
            if password == data.get("current"):
                raise ValueError("Choose a password that is different from the current one.")
        except ValueError as exc:
            return refuse(400, str(exc))
        hashed, now, fresh = generate_password_hash(password), utcnow(), secrets.token_urlsafe(32)
        with db.engine.begin() as connection:
            connection.execute(update(users).where(users.c.id == g.user_id).values(password_hash=hashed))
            connection.execute(delete(resets).where(resets.c.user_id == g.user_id))
            # Every other device is signed out. This one gets a new token.
            connection.execute(delete(sessions).where(sessions.c.user_id == g.user_id,
                                                      sessions.c.id != g.auth["id"]))
            connection.execute(update(sessions).where(sessions.c.id == g.auth["id"]).values(
                token_hash=digest(fresh), previous_hash=None, rotated_at=now))
        result = dict(ok=True, message="Password changed. Other devices were signed out.")
        if g.auth["kind"] == "web":
            g.fresh_token = (fresh, int((g.auth["expires_at"] - now).total_seconds()))
        else:
            result["token"] = fresh
        return jsonify(result)

    @app.post("/api/v1/auth/delete-account")
    def delete_account():
        data = json_body() or request.form
        if str(data.get("email", "")).strip().lower() != g.auth["email"]:
            return refuse(400, "Type the email address of this account to confirm.")
        error = confirmed_password(data)
        if error:
            return error
        with db.engine.begin() as connection:
            erase_rows(connection, g.user_id)
            connection.execute(delete(users).where(users.c.id == g.user_id))
        erase_files(g.user_id)
        g.pop("fresh_token", None)
        response = jsonify(ok=True)
        clear_cookie(response, "mylife_session")
        return response

    # ---- server owner commands ----------------------------------------
    @app.cli.command("create-user")
    @click.argument("email")
    @click.password_option()
    def create_user_command(email, password):
        """Create an account from the server console."""
        try:
            create_user(email, password)
        except ValueError as exc:
            raise click.ClickException(str(exc))
        click.echo("Account created.")

    @app.cli.command("reset-link")
    @click.argument("email")
    def reset_link_command(email):
        """Print a single-use password reset link for one account."""
        user = find_user(email.strip().lower())
        if not user:
            raise click.ClickException("No account uses that email.")
        click.echo("Valid for 30 minutes. Share it privately:")
        click.echo(reset_url(create_reset_token(user["id"])))

    app.extensions["auth"] = dict(create_user=create_user, find_user=find_user,
                                  create_reset_token=create_reset_token)
    return User
