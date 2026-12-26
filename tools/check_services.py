"""Try a cloud database and an email account before the app relies on them.

Run it on your own computer, by double-clicking Check_My_Services.bat or with
    sh launch.sh --check
It asks for each secret without showing it. Nothing is saved or printed, and
the only places a secret goes are the database and mail server themselves.

The database check runs the real app inside a temporary schema with a made-up
account, restores a backup of it into a second one, then removes both. Tables that are already there are not read
or changed.
"""
import getpass
import os
import re
import secrets
import smtplib
import ssl
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

try:
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict
except ImportError:
    raise SystemExit("This computer blocked the PostgreSQL driver, which Smart App Control does. Leave that on and "
                     "run the check in GitHub Codespaces instead: see docs/CLOUD_AND_RECOVERY.md")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
GMAIL = "smtp.gmail.com"


class CheckFailed(Exception):
    """The message is safe to show: it never contains a secret."""


class BadPaste(CheckFailed):
    """What arrived cannot be right, so nothing was contacted and it is worth asking again."""


def visible(text):
    """Drop spaces and the invisible characters that copying from a web page can add."""
    return "".join(char for char in text if not char.isspace() and unicodedata.category(char) not in ("Cc", "Cf"))


def ask_secret(prompt):
    """Read a secret without showing it. Ctrl+V works in every Windows window."""
    secret = getpass.getpass(prompt)
    if os.name == "nt" and "\x16" in secret:
        # Older windows pass the key itself on instead of pasting.
        secret = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"],
                                capture_output=True, text=True, timeout=30).stdout
    return secret.strip()


def clean_url(pasted):
    """Find the address in whatever Neon copies: alone, in a psql command or in a settings line."""
    found = re.search(r"postgres(?:ql)?://[^\s'\"]+", pasted)
    if not found:
        size = len(visible(pasted))
        hint = {True: "The paste did not arrive.", False: f"{size} characters arrived."}[size < 2]
        if visible(pasted).startswith("npg_"):
            hint = "That is only the password."
        raise BadPaste(hint + " The connection string contains postgresql:// near its start. "
                       "In Neon press Connect, then the copy button beside the string.")
    url = visible(found.group())
    try:
        parts = conninfo_to_dict(url)
    except psycopg.Error:
        raise BadPaste("The connection string is incomplete. Copy it again with the Copy button.")
    if not parts.get("password") or set(parts["password"]) == {"*"}:
        raise BadPaste("The password is hidden in that text. Choose Show password first, then copy again.")
    host = parts.get("host", "")
    if host not in ("localhost", "127.0.0.1") and parts.get("sslmode") not in ("require", "verify-ca", "verify-full"):
        raise CheckFailed("The connection string must contain sslmode=require, so the connection is encrypted.")
    # The temporary schema needs a direct connection, not Neon's shared pool.
    return url.replace("-pooler.", ".", 1) if "-pooler." in host else url


def run_step(step, url, schema, folder):
    env = {name: value for name, value in os.environ.items() if not name.startswith("MYLIFE_")}
    env |= dict(DATABASE_URL=url, MYLIFE_CHECK_SCHEMA=schema, MYLIFE_CHECK_FOLDER=folder)
    try:
        result = subprocess.run([sys.executable, "-B", __file__, step], cwd=ROOT, timeout=300, env=env,
                                capture_output=True, text=True)
    except subprocess.TimeoutExpired:
        raise CheckFailed("The app did not finish its trial within five minutes.") from None
    if result.returncode:
        # Only the kind of error: the full text could name the server.
        last = (result.stderr.strip().splitlines() or ["unknown"])[-1].split(":")[0]
        part = "trial" if step == "--trial" else "backup and restore"
        raise CheckFailed(f"The app could connect but its {part} failed ({last}).")


def check_database(url):
    schema = "mylife_check_" + secrets.token_hex(6)
    try:
        connection = psycopg.connect(url, connect_timeout=20, autocommit=True)
    except psycopg.Error as exc:
        reason = "The password was refused." if "password authentication" in str(exc) else \
            "The server could not be reached. Check your internet connection and copy the string again."
        raise CheckFailed(reason) from None
    with connection:
        version = connection.info.server_version // 10000
        used = connection.execute("SELECT count(*) FROM information_schema.tables "
                                  "WHERE table_schema = 'public'").fetchone()[0]
        try:
            for name in (schema, schema + "_restored"):
                connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(name)))
        except psycopg.Error:
            raise CheckFailed("This database user is not allowed to create tables.") from None
        try:
            with tempfile.TemporaryDirectory() as folder:
                for step, name in (("--trial", schema), ("--restore", schema + "_restored")):
                    run_step(step, url, name, folder)
        finally:
            for name in (schema, schema + "_restored"):
                connection.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(name)))
    return version, used


def confined_app():
    """Load the app with every PostgreSQL connection confined to the temporary schema."""
    from sqlalchemy import event
    from sqlalchemy.engine import Engine
    schema = os.environ["MYLIFE_CHECK_SCHEMA"]

    @event.listens_for(Engine, "connect")
    def confine(connection, _):
        if not isinstance(connection, psycopg.Connection):
            return  # The backup is a local SQLite file.
        # Outside a transaction, so a later rollback cannot undo it.
        connection.autocommit = True
        connection.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
        if connection.execute("SELECT current_schema()").fetchone()[0] != schema:
            raise RuntimeError("not the temporary schema")
        connection.autocommit = False

    # The app creates its tables when it is imported, so this comes last.
    import app
    return app


def trial():
    """First step, in its own process: use the app, then back it up."""
    project = confined_app()
    client = project.app.test_client()
    password = secrets.token_urlsafe(16)
    made = client.post("/api/v1/auth/register", json={"email": "trial@example.test", "password": password})
    assert made.status_code == 200, "register"
    headers = {"Authorization": "Bearer " + made.json["token"]}
    saved = client.post("/api/v1/records/tasks", headers=headers, json={
        "values": {"title": "Trial task", "priority": "High"}, "operation_id": "trial"})
    assert saved.status_code == 200, "save"
    found = client.get("/api/v1/tasks", headers=headers).json
    assert [row["title"] for row in found] == ["Trial task"], "read"
    assert client.get("/health/ready").status_code == 200, "ready"
    with project.app.app_context():
        project.database_copy.write_backup(project.db.engine, project.db.metadata, os.environ["MYLIFE_CHECK_FOLDER"])


def restore():
    """Second step: load that backup into the other, empty schema. Every value is compared."""
    project = confined_app()
    [backup] = Path(os.environ["MYLIFE_CHECK_FOLDER"]).glob("server-*.db")
    with project.app.app_context():
        counts = project.database_copy.read_file(backup, project.db.engine, project.db.metadata)
    assert (counts["users"], counts["tasks"]) == (1, 1), "restore"


def check_mail(address, password, host=GMAIL, ports=(587, 465)):
    """Send one test email from the address to itself. Returns the port that worked."""
    from auth import send_mail
    address, password = visible(address), visible(password)
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", address) or not address.isascii():
        raise BadPaste("That is not a complete email address.")
    if host == GMAIL and not re.fullmatch(r"[A-Za-z0-9]{16}", password):
        raise BadPaste(f"An app password is exactly 16 letters, but {len(password)} characters arrived. "
                          "Nothing was sent. Copy it again, or type it by hand.")
    unreachable = []
    for port in ports:
        config = dict(SMTP_HOST=host, SMTP_PORT=port, SMTP_USER=address, SMTP_PASSWORD=password, SMTP_FROM=address)
        try:
            send_mail(address, "MyLife OS can send email", "This test came from the MyLife OS service check. "
                      "Password reset and confirmation emails will come from this address.", config)
            return port
        except smtplib.SMTPAuthenticationError as exc:
            raise CheckFailed(f"Gmail was reached but refused the sign-in (code {exc.smtp_code}). Check the address, "
                              "and use an app password made in that same account, not its normal password.") from None
        except smtplib.SMTPServerDisconnected:
            raise CheckFailed("Gmail was reached but closed the connection. Wait 15 minutes and try again.") from None
        except smtplib.SMTPException as exc:
            # The reply itself can repeat the address, so only its kind is shown.
            raise CheckFailed(f"Gmail was reached but did not accept the message ({type(exc).__name__}).") from None
        except ssl.SSLError:
            raise CheckFailed("The encrypted connection could not be trusted. A network filter or antivirus "
                              "program may be reading it. Nothing was sent.") from None
        except OSError as exc:
            unreachable.append(f"port {port}: {type(exc).__name__}")
    raise CheckFailed("This network does not let programs reach the mail server (" + ", ".join(unreachable) +
                      "). Your address and password were not tried, so they may be fine.")


def check_database_and_report(pasted):
    url = clean_url(pasted)
    print("Checking the database. This can take a minute...", flush=True)
    version, used = check_database(url)
    print(f"  Database OK. PostgreSQL {version}, and the app, a backup and a restore worked on it. "
          "The trial data was removed.")
    if used:
        print(f"  Note: this database already holds {used} tables. They were not touched.")


def check_mail_and_report(address):
    port = check_mail(address, ask_secret("App password for that address: "))
    print(f"  Email OK on port {port}. Look for the test message in that inbox.")


def attempt(name, question, check):
    """Ask, then check. A bad paste is asked for again. Returns the result to show at the end."""
    for tries_left in (2, 1, 0):
        answer = question()
        if not visible(answer) and "\x16" not in answer:
            return "not checked"
        try:
            check(answer)
            return "OK"
        except BadPaste as exc:
            print(f"  {name} problem:", exc, "Try again." if tries_left else "")
        except CheckFailed as exc:
            print(f"  {name} problem:", exc)
            break
    return "PROBLEM, see above"


def main():
    print("MyLife OS service check. What you paste stays hidden and is not saved.")
    print("Nothing appears while you paste a secret. Paste with Ctrl+V or a right-click, then press Enter.\n")
    database = attempt("Database", lambda: ask_secret("Neon connection string (Enter to skip): "),
                       check_database_and_report)
    mail = attempt("Email", lambda: input("\nGmail address that sends the app's emails (Enter to skip): "),
                   check_mail_and_report)
    print(f"\nRESULT   Database: {database}   Email: {mail}")
    print("You can share the RESULT line. Never share the secrets themselves.")
    return 1 if "PROBLEM, see above" in (database, mail) else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--trial"]:
        trial()
    elif sys.argv[1:] == ["--restore"]:
        restore()
    else:
        raise SystemExit(main())
