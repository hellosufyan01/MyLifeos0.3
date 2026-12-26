"""Copy the whole database, for backups, restores and moving to PostgreSQL.

``transfer.py`` handles one person's records. This module is for the server
owner: it copies every account, keeps all ids, and compares both sides before
anything is committed. Sign-in sessions and emailed links are left out, so a
stolen backup cannot be used to sign in and people sign in again after a move.
"""
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import create_engine, func, insert, select, text

NOT_COPIED = ("auth_sessions", "password_resets", "email_confirmations", "auth_attempts")
# Rows the application creates by itself in a new database.
STARTER = ("schema_version", "change_version")
BATCH = 1000
AUTOMATIC_EVERY = timedelta(hours=20)
ROOT = Path(__file__).resolve().parent


class CopyError(RuntimeError):
    """The copy was refused or did not match. The target was not changed."""


def copied_tables(metadata):
    return [table for table in metadata.sorted_tables if table.name not in NOT_COPIED]


def plain(value):
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    return value.isoformat() if isinstance(value, datetime) else value


def fingerprint(connection, table):
    """Row count and a digest of every value, the same on both databases."""
    count, digests = 0, []
    for row in connection.execute(select(table)):
        count += 1
        digests.append(hashlib.sha256(json.dumps([plain(v) for v in row], default=str).encode()).digest())
    # Sorted, because databases order text keys differently.
    return count, hashlib.sha256(b"".join(sorted(digests))).hexdigest()


@contextmanager
def snapshot(engine):
    """One consistent view of the source, even while the app is running."""
    if engine.dialect.name == "postgresql":
        engine = engine.execution_options(isolation_level="REPEATABLE READ")
    with engine.connect() as connection:
        if engine.dialect.name == "sqlite":
            connection.exec_driver_sql("BEGIN")
        yield connection


def check_references(source, tables):
    """SQLite does not enforce references, but PostgreSQL will."""
    for table in tables:
        for key in table.foreign_keys:
            parent = key.column
            broken = source.execute(select(func.count()).select_from(table).where(
                key.parent.is_not(None), ~select(parent).where(parent == key.parent)
                .correlate(table).exists())).scalar()
            if broken:
                raise CopyError(f"{broken} rows in {table.name} point to a missing {parent.table.name} row.")


def copy_all(source_engine, target_engine, metadata):
    """Copy into an empty database in one transaction. Returns rows per table."""
    tables, counts = copied_tables(metadata), {}
    with snapshot(source_engine) as source, target_engine.begin() as target:
        if target_engine.dialect.name == "postgresql":
            # The same lock the schema upgrade uses.
            target.execute(text("SELECT pg_advisory_xact_lock(7319060)"))
        for table in metadata.sorted_tables:
            if table.name not in STARTER and target.execute(select(table).limit(1)).first():
                raise CopyError(f"The target database already holds data ({table.name}). Use an empty one.")
        check_references(source, tables)
        for table in reversed(tables):
            if table.name in STARTER:
                target.execute(table.delete())
        for table in tables:
            rows = source.execution_options(yield_per=BATCH).execute(select(table)).mappings()
            for batch in rows.partitions(BATCH):
                target.execute(insert(table), [dict(row) for row in batch])
            before, after = fingerprint(source, table), fingerprint(target, table)
            if before != after:
                raise CopyError(f"{table.name} does not match after copying.")
            counts[table.name] = after[0]
            if target_engine.dialect.name == "postgresql" and "id" in table.c and table.c.id.autoincrement:
                sequence = target.execute(text("SELECT pg_get_serial_sequence(:name, 'id')"),
                                          {"name": f'"{table.name}"'}).scalar()
                if sequence:
                    # Copied ids do not move the counter that new rows take theirs from.
                    highest = target.execute(select(func.max(table.c.id))).scalar()
                    target.execute(text("SELECT setval(CAST(:name AS regclass), :value, :used)"),
                                   {"name": sequence, "value": highest or 1, "used": highest is not None})
    return counts


def write_backup(engine, metadata, folder, prefix="server", keep=14):
    """Save a verified copy of every account as one SQLite file."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    final = folder / f"{prefix}-{datetime.now():%Y%m%d-%H%M%S-%f}.db"
    # Built under another name, so a half-written file never looks like a backup.
    partial = final.with_suffix(".partial")
    partial.touch(mode=0o600)
    target = create_engine("sqlite:///" + str(partial))
    try:
        metadata.create_all(target)
        counts = copy_all(engine, target, metadata)
        target.dispose()
        partial.replace(final)
    finally:
        target.dispose()
        partial.unlink(missing_ok=True)
    for old in sorted(folder.glob(prefix + "-*.db"))[:-keep]:
        old.unlink(missing_ok=True)
    return final, counts


def automatic_backup(engine, metadata, folder):
    """A daily copy for a personal install. Returns the new file, or None."""
    newest = max((path.stat().st_mtime for path in Path(folder).glob("auto-*.db")), default=0)
    if datetime.now() - datetime.fromtimestamp(newest) < AUTOMATIC_EVERY:
        return None
    with engine.connect() as connection:
        if not connection.execute(select(metadata.tables["users"].c.id).limit(1)).first():
            return None
    return write_backup(engine, metadata, folder, "auto", 7)[0]


def read_file(path, target_engine, metadata):
    """Load a backup, or an existing local database, into an empty database.

    The file itself is never changed: a temporary copy is upgraded and read.
    """
    with tempfile.TemporaryDirectory() as temp:
        copy = Path(temp) / "source.db"
        try:
            with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as source, \
                    closing(sqlite3.connect(copy)) as target:
                source.backup(target)
                version = target.execute("SELECT version FROM schema_version WHERE id=1").fetchone()
                healthy = target.execute("PRAGMA quick_check").fetchone() == ("ok",)
        except sqlite3.Error:
            raise CopyError("This file is not a MyLife OS database.")
        if not healthy or not version:
            raise CopyError("This file is damaged or is not a MyLife OS database.")
        env = dict(os.environ, MYLIFE_DATABASE=str(copy))
        env.pop("DATABASE_URL", None)
        upgraded = subprocess.run([sys.executable, "-B", "-c", "import app"], cwd=ROOT, env=env,
                                  capture_output=True, text=True)
        if upgraded.returncode:
            raise CopyError("This file could not be upgraded to the current version.")
        source = create_engine("sqlite:///" + str(copy))
        try:
            return copy_all(source, target_engine, metadata)
        finally:
            source.dispose()
