"""Shared test setup. Tests only ever use a disposable database.

Set MYLIFE_TEST_DATABASE_URL to an empty, throwaway PostgreSQL database to run
the same tests against PostgreSQL. SQLite is used otherwise.
"""
import atexit
import os
import re
import sys
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TEMP = tempfile.TemporaryDirectory(dir=ROOT)
for name in ("DATABASE_URL", "MYLIFE_ENV", "MYLIFE_SECURE_COOKIES", "MYLIFE_ALLOW_REGISTRATION"):
    os.environ.pop(name, None)
os.environ["MYLIFE_DATABASE"] = str(Path(TEMP.name) / "test.db")
if os.environ.get("MYLIFE_TEST_DATABASE_URL"):
    os.environ["DATABASE_URL"] = os.environ["MYLIFE_TEST_DATABASE_URL"]

import app as project  # noqa: E402
from ownership import acting_as  # noqa: E402

# Child processes started by tests choose their own database.
os.environ.pop("DATABASE_URL", None)
PASSWORD = "correct horse battery"
USES_SQLITE = not os.environ.get("MYLIFE_TEST_DATABASE_URL")


def cleanup():
    with project.app.app_context():
        project.db.session.remove()
        project.db.engine.dispose()
    TEMP.cleanup()


atexit.register(cleanup)


def new_email(label="user"):
    return f"{label}-{uuid.uuid4().hex[:10]}@example.test"


def create_user(email=None, password=PASSWORD):
    email = email or new_email()
    with project.app.app_context():
        user_id = project.app.extensions["auth"]["create_user"](email, password)
    return user_id, email


def clear_rate_limits():
    with project.app.app_context(), project.db.engine.begin() as connection:
        connection.execute(project.db.metadata.tables["auth_attempts"].delete())


def form_token(client, path="/login"):
    page = client.get(path).get_data(as_text=True)
    return re.search(r'name="_csrf" value="([0-9a-f]+)"', page).group(1)


def login(email, password=PASSWORD):
    """A browser-like client: signed in by cookie and sending its CSRF token."""
    clear_rate_limits()
    client = project.app.test_client()
    response = client.post("/login", data={"email": email, "password": password, "_csrf": form_token(client)})
    assert response.status_code == 302, response.get_data(as_text=True)
    page = client.get("/").get_data(as_text=True)
    client.environ_base["HTTP_X_CSRF_TOKEN"] = re.search(r'name="csrf-token" content="([0-9a-f]+)"', page).group(1)
    return client


@contextmanager
def as_user(user_id):
    with project.app.app_context(), acting_as(user_id):
        yield
