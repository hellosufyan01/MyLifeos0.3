"""Upgrading a single-user database, then claiming its records.

Runs on SQLite, and on PostgreSQL when MYLIFE_TEST_DATABASE_URL is set.
"""
import os
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
import unittest
import uuid
from contextlib import closing
from datetime import datetime
from pathlib import Path

from sqlalchemy import Boolean, Column, DateTime, Integer, MetaData, Numeric, String, Table, create_engine, inspect, select, text
from sqlalchemy.engine import make_url

import support
from support import project

from ownership import Owned

NEW_TABLES = {"users", "auth_sessions", "password_resets", "email_confirmations", "auth_attempts", "legacy_claim",
              "routine_templates", "user_preference", "user_operation", "user_revision"}


def private_legacy_tables():
    return [m.local_table.name for m in project.db.Model.registry.mappers
            if issubclass(m.class_, Owned) and m.local_table.name not in NEW_TABLES]


def legacy_metadata():
    """The schema as it was before accounts: the same tables without owners."""
    metadata = MetaData()
    for table in project.db.metadata.sorted_tables:
        if table.name not in NEW_TABLES:
            Table(table.name, metadata, *[
                Column(c.name, c.type, *[type(f)(f.target_fullname) for f in c.foreign_keys],
                       primary_key=c.primary_key, nullable=c.nullable)
                for c in table.columns if c.name != "user_id"])
    return metadata


def sample_value(column):
    if column.name == "id" and isinstance(column.type, String):
        return "legacy"
    if column.name == "id":
        return 7
    if column.name.endswith("_id"):
        return 7
    if isinstance(column.type, Boolean):
        return True
    if isinstance(column.type, DateTime):
        return datetime(2026, 1, 2, 3, 4, 5)
    if isinstance(column.type, (Integer, Numeric)):
        return 5
    special = {"zone": "UTC", "repeat": "daily", "frequency": "daily", "active_start": "09:00",
               "active_end": "21:00", "clock_time": "08:00:00", "key": "name"}
    if column.name in special:
        return special[column.name]
    return "2026-01-02" if column.name in ("day", "next_day") else "legacy"


def build_legacy(url):
    engine = create_engine(url)
    metadata = legacy_metadata()
    try:
        metadata.create_all(engine)
        with engine.begin() as connection:
            for table in metadata.sorted_tables:
                row = {c.name: sample_value(c) for c in table.columns}
                if table.name in ("schema_version", "change_version"):
                    row = {"id": 1, "version": 5 if table.name == "schema_version" else 3}
                connection.execute(table.insert().values(**row))
    finally:
        engine.dispose()


def snapshot(url):
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            result = {}
            for table in legacy_metadata().sorted_tables:
                result[table.name] = [tuple(r) for r in connection.execute(select(table).order_by(*table.primary_key))]
            return result
    finally:
        engine.dispose()


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=support.ROOT)
        self.addCleanup(self.temp.cleanup)
        server = os.environ.get("MYLIFE_TEST_DATABASE_URL")
        if server:
            name = "mylife_migration_" + uuid.uuid4().hex[:10]
            url = make_url(server.replace("postgresql://", "postgresql+psycopg://"))
            admin = create_engine(url, isolation_level="AUTOCOMMIT")
            with admin.connect() as connection:
                connection.execute(text(f"CREATE DATABASE {name}"))

            def drop():
                with admin.connect() as connection:
                    connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
                admin.dispose()

            self.addCleanup(drop)
            self.url = url.set(database=name).render_as_string(hide_password=False)
            self.env = dict(os.environ, DATABASE_URL=self.url)
        else:
            path = Path(self.temp.name) / "legacy.db"
            self.url = "sqlite:///" + str(path)
            self.env = dict(os.environ, MYLIFE_DATABASE=str(path))
            self.env.pop("DATABASE_URL", None)

    def run_app(self, code, stream="stdout"):
        result = subprocess.run([sys.executable, "-B", "-c", textwrap.dedent(code)], cwd=support.ROOT,
                                env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return getattr(result, stream)

    def test_upgrade_keeps_every_row_and_claim_assigns_them_once(self):
        build_legacy(self.url)
        before = snapshot(self.url)
        warning = self.run_app("import app", stream="stderr")
        self.assertIn("claim-legacy-data", warning)
        self.run_app("import app")  # A second start must change nothing.
        after = snapshot(self.url)
        for name, rows in before.items():
            if name != "schema_version":
                self.assertEqual(after[name], rows, name)
        self.assertEqual(after["schema_version"], [(1, 7)])
        engine = create_engine(self.url)
        try:
            inspector = inspect(engine)
            for name in private_legacy_tables():
                self.assertIn("user_id", {c["name"] for c in inspector.get_columns(name)}, name)
                with engine.connect() as connection:
                    self.assertIsNone(connection.execute(text(f'SELECT user_id FROM "{name}"')).scalar(), name)
        finally:
            engine.dispose()

        self.run_app("""
            import app
            from ownership import acting_as, owned
            private = [m.class_ for m in app.db.Model.registry.mappers
                       if issubclass(m.class_, app.Owned) and m.local_table.name not in
                       ("user_preference", "user_operation", "user_revision", "routine_templates")]
            with app.app.app_context():
                make = app.app.extensions["auth"]["create_user"]
                first = make("first@example.test", "correct horse battery")
                second = make("second@example.test", "correct horse battery")
                # Before anyone claims them, legacy rows are invisible to everyone.
                with acting_as(first):
                    assert all(owned(model).count() == 0 for model in private)
            runner = app.app.test_cli_runner()
            declined = runner.invoke(args=["claim-legacy-data", "first@example.test"], input="n\\n")
            assert declined.exit_code != 0, declined.output
            with app.app.app_context():
                with acting_as(first):
                    assert all(owned(model).count() == 0 for model in private)
            result = runner.invoke(args=["claim-legacy-data", "first@example.test"], input="y\\n")
            assert result.exit_code == 0, result.output
            assert runner.invoke(args=["claim-legacy-data", "first@example.test", "--yes"]).exit_code == 0
            refused = runner.invoke(args=["claim-legacy-data", "second@example.test", "--yes"])
            assert refused.exit_code != 0, refused.output
            with app.app.app_context():
                with acting_as(first):
                    for model in private:
                        assert owned(model).count() == 1, model.__name__
                    assert app.preference_row("name").value == "legacy"
                    assert app.previous_operation("legacy") is not None
                with acting_as(second):
                    assert all(owned(model).count() == 0 for model in private)
                    assert app.preference_row("name") is None
        """)
        self.assertEqual(snapshot(self.url)["preference"], before["preference"])
        if self.url.startswith("sqlite"):
            folder = Path(self.temp.name) / "backups"
            saved = list(folder.glob("pre-migration-*.db"))
            self.assertEqual(len(saved), 1)
            self.assertTrue(list(folder.glob("pre-claim-*.db")))
            with closing(sqlite3.connect(saved[0])) as connection:
                self.assertEqual(connection.execute("SELECT version FROM schema_version").fetchone()[0], 5)

    def test_fresh_database_starts_at_the_current_version(self):
        self.run_app("import app")
        engine = create_engine(self.url)
        try:
            with engine.connect() as connection:
                self.assertEqual(connection.execute(text("SELECT version FROM schema_version")).scalar(), 7)
        finally:
            engine.dispose()

    def test_several_processes_can_start_on_a_new_database(self):
        # Hosts start more than one worker. Each one tries to create the tables.
        if not self.url.startswith("sqlite"):
            self.skipTest("PostgreSQL uses its own lock.")
        env = dict(os.environ, MYLIFE_DATABASE=str(Path(self.temp.name) / "shared.db"))
        env.pop("DATABASE_URL", None)
        workers = [subprocess.Popen([sys.executable, "-B", "-c", "import app"], cwd=Path(__file__).resolve().parents[1],
                                    env=env, stderr=subprocess.PIPE, text=True) for _ in range(4)]
        for worker in workers:
            errors = worker.communicate(timeout=90)[1]
            self.assertEqual(worker.returncode, 0, errors)


if __name__ == "__main__":
    unittest.main()
