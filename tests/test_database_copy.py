"""Whole-database backup, restore drill and SQLite to PostgreSQL move.

The target is PostgreSQL when MYLIFE_TEST_DATABASE_URL is set.
"""
import contextlib
import hashlib
import os
import sqlite3
import unittest
import uuid
from contextlib import closing
from pathlib import Path
from unittest import mock

from sqlalchemy import create_engine, insert, select, text

import support
from support import project
from test_ownership import person

import database_copy
from database_copy import CopyError, copied_tables, copy_all, fingerprint, read_file, write_backup

db = project.db
metadata = db.metadata


def contents(engine):
    with engine.connect() as connection:
        return {t.name: fingerprint(connection, t) for t in copied_tables(metadata)}


class DatabaseCopyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with project.app.app_context():
            cls.source = db.engine
        cls.people = [person("ALPHA"), person("BRAVO")]
        cls.folder = Path(support.TEMP.name) / "copies"

    def empty_target(self):
        """A new empty database of the kind under test, with the starter rows."""
        name = "copy_" + uuid.uuid4().hex[:12]
        if support.USES_SQLITE:
            engine = create_engine("sqlite:///" + str(Path(support.TEMP.name) / (name + ".db")))
        else:
            with self.source.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
                connection.execute(text(f"CREATE DATABASE {name}"))
            engine = create_engine(self.source.url.set(database=name))
            self.addCleanup(self.drop, name)
        self.addCleanup(engine.dispose)
        metadata.create_all(engine)
        with engine.begin() as connection:
            connection.execute(insert(metadata.tables["schema_version"]).values(id=1, version=6))
            connection.execute(insert(metadata.tables["change_version"]).values(id=1, version=0))
        return engine

    def drop(self, name):
        with self.source.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))

    def test_backup_and_restore_drill(self):
        path, counts = write_backup(self.source, metadata, self.folder)
        self.assertGreater(counts["tasks"], 1)
        before = hashlib.sha256(path.read_bytes()).hexdigest()
        target = self.empty_target()
        self.assertEqual(read_file(path, target, metadata), counts)
        self.assertEqual(contents(target), contents(self.source))
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), before)
        for table in copied_tables(metadata):
            if table.name in ("planner_notices", "checkin", "goal_progress", "user_preference", "users"):
                self.assertGreater(counts[table.name], 0, table.name)

    def test_new_rows_after_a_restore_get_unused_ids(self):
        target = self.empty_target()
        copy_all(self.source, target, metadata)
        users = metadata.tables["users"]
        with target.begin() as connection:
            highest = max(connection.execute(select(users.c.id)).scalars())
            row = dict(connection.execute(select(users)).mappings().first(), email=support.new_email())
            row.pop("id")
            new = connection.execute(insert(users).values(**row)).inserted_primary_key[0]
        self.assertGreater(new, highest)

    def test_backups_hold_no_sessions_and_are_private(self):
        path, _ = write_backup(self.source, metadata, self.folder)
        with closing(sqlite3.connect(path)) as connection:
            for name in database_copy.NOT_COPIED:
                self.assertEqual(connection.execute(f"SELECT count(*) FROM {name}").fetchone()[0], 0, name)
        if os.name == "posix":
            self.assertEqual(path.stat().st_mode & 0o077, 0)

    def test_a_database_with_records_is_never_overwritten(self):
        path, _ = write_backup(self.source, metadata, self.folder)
        before = contents(self.source)
        with self.assertRaises(CopyError):
            read_file(path, self.source, metadata)
        self.assertEqual(contents(self.source), before)

    def test_a_failed_copy_changes_nothing(self):
        target = self.empty_target()
        before = contents(target)
        real = database_copy.fingerprint
        def altered(connection, table):
            count, digest = real(connection, table)
            return (count, "different") if connection.engine is target and table.name == "routine" else (count, digest)
        database_copy.fingerprint = altered
        try:
            with self.assertRaisesRegex(CopyError, "routine"):
                copy_all(self.source, target, metadata)
        finally:
            database_copy.fingerprint = real
        self.assertEqual(contents(target), before)

    def test_missing_parents_are_reported(self):
        path, _ = write_backup(self.source, metadata, self.folder)
        with closing(sqlite3.connect(path)) as connection:
            connection.execute("UPDATE checkin SET habit_id = 999999 WHERE id = (SELECT min(id) FROM checkin)")
            connection.commit()
        with self.assertRaisesRegex(CopyError, "checkin"):
            read_file(path, self.empty_target(), metadata)

    def test_other_files_are_refused(self):
        self.folder.mkdir(exist_ok=True)
        text_file, other = self.folder / "notes.db", self.folder / "other.db"
        text_file.write_text("not a database" * 100)
        with closing(sqlite3.connect(other)) as connection:
            connection.execute("CREATE TABLE t (id INTEGER)")
            connection.commit()
        for path in (text_file, other):
            with self.assertRaises(CopyError):
                read_file(path, self.empty_target(), metadata)

    def test_only_the_newest_copies_are_kept(self):
        folder = self.folder / "rotation"
        made = [write_backup(self.source, metadata, folder, keep=2)[0] for _ in range(3)]
        self.assertEqual(sorted(folder.iterdir()), made[1:])

    def test_automatic_copy_is_made_once_a_day(self):
        folder = self.folder / "automatic"
        self.assertTrue(database_copy.automatic_backup(self.source, metadata, folder))
        self.assertIsNone(database_copy.automatic_backup(self.source, metadata, folder))
        self.assertEqual(len(list(folder.iterdir())), 1)

    def test_the_launcher_makes_a_copy_but_the_demo_does_not(self):
        with mock.patch.object(database_copy, "automatic_backup") as copy:
            with mock.patch.dict(project.app.config, DEMO_LOGIN=["demo", "demo"]):
                project.automatic_backup()
            copy.assert_not_called()
            project.automatic_backup()
            self.assertEqual(copy.call_count, 1 if support.USES_SQLITE else 0)
            copy.side_effect = OSError("disk full")
            with self.assertLogs(project.app.logger) if support.USES_SQLITE else contextlib.nullcontext():
                project.automatic_backup()

    def test_command_reports_without_showing_records(self):
        runner = project.app.test_cli_runner()
        folder = self.folder / "command"
        saved = runner.invoke(args=["backup-database", "--folder", str(folder)])
        self.assertEqual(saved.exit_code, 0, saved.output)
        refused = runner.invoke(args=["import-database", str(next(folder.iterdir()))])
        self.assertEqual(refused.exit_code, 1)
        self.assertIn("Nothing was imported", refused.output)
        self.assertNotIn("ALPHA", saved.output + refused.output)


if __name__ == "__main__":
    unittest.main()
