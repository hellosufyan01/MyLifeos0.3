"""Try a cloud database and an email account before the app relies on them.

Run it on your own computer, by double-clicking Check_My_Services.bat or with
    sh launch.sh --check
It asks for each secret without showing it. Nothing is saved or printed, and
the only places a secret goes are the database and mail server themselves.

The database check runs the real app inside a temporary schema with a made-up
account, then removes that schema. Tables that are already there are not read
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


def clean_url(pasted):
    """Accept what Neon's Connect window copies, including the psql form."""
    url = pasted.strip()
    if url.startswith("psql "):
        url = url[5:].strip()
    url = url.strip("'\"")
    if not url.startswith(("postgresql://", "postgres://")):
        raise CheckFailed("That is not a connection string. It should start with postgresql://")
    try:
        parts = conninfo_to_dict(url)
    except psycopg.Error:
        raise CheckFailed("The connection string is incomplete. Copy it again with the Copy button.")
    if not parts.get("password") or set(parts["password"]) == {"*"}:
        raise CheckFailed("The password is hidden in that text. Choose Show password first, then copy again.")
    host = parts.get("host", "")
    if host not in ("localhost", "127.0.0.1") and parts.get("sslmode") not in ("require", "verify-ca", "verify-full"):
        raise CheckFailed("The connection string must contain sslmode=require, so the connection is encrypted.")
    # The temporary schema needs a direct connection, not Neon's shared pool.
    return url.replace("-pooler.", ".", 1) if "-pooler." in host else url


def check_database(pasted):
    url = clean_url(pasted)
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
            connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        except psycopg.Error:
            raise CheckFailed("This database user is not allowed to create tables.") from None
        try:
            env = {name: value for name, value in os.environ.items() if not name.startswith("MYLIFE_")}
            result = subprocess.run([sys.executable, "-B", __file__, "--trial"], cwd=ROOT, timeout=300,
                                    env=dict(env, DATABASE_URL=url, MYLIFE_CHECK_SCHEMA=schema), capture_output=True, text=True)
        except subprocess.TimeoutExpired:
            raise CheckFailed("The app did not finish its trial within five minutes.") from None
        finally:
            connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
    if result.returncode:
        # Only the kind of error: the full text could name the server.
        last = (result.stderr.strip().splitlines() or ["unknown"])[-1].split(":")[0]
        raise CheckFailed(f"The app could connect but its trial failed ({last}).")
    return version, used


def trial():
    """Runs in its own process. Every connection is confined to the temporary schema."""
    from sqlalchemy import event
    from sqlalchemy.engine import Engine
    schema = os.environ["MYLIFE_CHECK_SCHEMA"]

    @event.listens_for(Engine, "connect")
    def confine(connection, _):
        # Outside a transaction, so a later rollback cannot undo it.
        connection.autocommit = True
        connection.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
        if connection.execute("SELECT current_schema()").fetchone()[0] != schema:
            raise RuntimeError("not the temporary schema")
        connection.autocommit = False

    # The app creates its tables when it is imported, so this comes last.
    from app import app
    client = app.test_client()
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


def visible(text):
    """Drop spaces and the invisible characters that copying from a web page can add."""
    return "".join(char for char in text if not char.isspace() and unicodedata.category(char) not in ("Cc", "Cf"))


def check_mail(address, password, host=GMAIL, ports=(587, 465)):
    """Send one test email from the address to itself. Returns the port that worked."""
    from auth import send_mail
    address, password = visible(address), visible(password)
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", address) or not address.isascii():
        raise CheckFailed("That is not a complete email address.")
    if host == GMAIL and not re.fullmatch(r"[A-Za-z0-9]{16}", password):
        raise CheckFailed(f"An app password is exactly 16 letters, but {len(password)} characters arrived. "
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


def main():
    print("MyLife OS service check. What you paste stays hidden and is not saved.")
    print("Nothing appears while you paste a secret. That is normal: paste, then press Enter.")
    print("In a Windows window, paste with a right-click. In a browser, use Ctrl+V.\n")
    failed = False
    url = getpass.getpass("Neon connection string (Enter to skip): ")
    if url.strip():
        print("Checking the database. This can take a minute...")
        try:
            version, used = check_database(url)
            print(f"  Database OK. PostgreSQL {version}, and the app ran on it. The trial data was removed.")
            if used:
                print(f"  Note: this database already holds {used} tables. They were not touched.")
        except CheckFailed as exc:
            failed = True
            print("  Database problem:", exc)
    address = input("\nGmail address that sends the app's emails (Enter to skip): ").strip()
    if address:
        try:
            port = check_mail(address, getpass.getpass("App password for that address: "))
            print(f"  Email OK on port {port}. Look for the test message in that inbox.")
        except CheckFailed as exc:
            failed = True
            print("  Email problem:", exc)
    print("\nFinished. You can tell Claude the result, but never send the secrets themselves.")
    return 1 if failed else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--trial"]:
        trial()
    else:
        raise SystemExit(main())
