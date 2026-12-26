"""Per-user backup and restore.

A backup is an SQLite file holding one account's rows, with no owner column and
no login data. Restoring replaces only the signed-in user's records, gives
every row a new id, and never trusts an owner or id from the uploaded file.
The same format reads backups made before accounts existed.
"""
import json
import sqlite3
import tempfile
import time as clock
from contextlib import closing
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import Boolean, Column, DateTime, Integer, MetaData, Numeric, String, Table, create_engine, delete, insert, select

SCHEMA_VERSION = 7
ROW_LIMIT = 100_000
READ_SECONDS = 10
PREFERENCE_KEYS = ("name", "dashboard_widgets")


def private_tables(db):
    """Tables that travel in a backup, parents before children."""
    names = ["habits", "tasks", "expenses", "income", "budgets", "goals", "fitness", "nutrition",
             "study", "sleep", "mood", "journal", "routine", "checkin", "goal_progress",
             "planner_water", "planner_reminders", "planner_notices", "planner_repeat_tasks",
             "planner_occurrences", "planner_subtasks", "routine_templates"]
    return [db.metadata.tables[name] for name in names]


# child table -> {column: parent table}
LINKS = {"checkin": {"habit_id": "habits"}, "goal_progress": {"goal_id": "goals"},
         "planner_notices": {"reminder_id": "planner_reminders"},
         "planner_occurrences": {"series_id": "planner_repeat_tasks", "task_id": "tasks"},
         "planner_subtasks": {"task_id": "tasks"}}


def build_backup(db, user_id):
    """Return the bytes of an SQLite backup of one user's records."""
    metadata = MetaData()

    def mirror(table):
        columns = [Column(c.name, c.type, primary_key=c.primary_key) for c in table.columns if c.name != "user_id"]
        return Table(table.name, metadata, *columns)

    pairs = [(table, mirror(table)) for table in private_tables(db)]
    preference = mirror(db.metadata.tables["preference"])
    version = mirror(db.metadata.tables["schema_version"])
    preferences = db.metadata.tables["user_preference"]
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "backup.db"
        target = create_engine("sqlite:///" + str(path))
        try:
            metadata.create_all(target)
            engine = db.engine
            if engine.dialect.name == "postgresql":
                engine = engine.execution_options(isolation_level="REPEATABLE READ")
            with engine.connect() as source, target.begin() as out:
                # One snapshot, so a concurrent write cannot split parents from children.
                if engine.dialect.name == "sqlite":
                    source.exec_driver_sql("BEGIN")
                for table, copy in pairs:
                    query = select(table).where(table.c.user_id == user_id).order_by(table.c.id)
                    rows = [{k: v for k, v in row.items() if k != "user_id"}
                            for row in source.execute(query).mappings()]
                    if rows:
                        out.execute(insert(copy), rows)
                query = select(preferences.c.key, preferences.c.value).where(preferences.c.user_id == user_id)
                rows = [dict(row) for row in source.execute(query).mappings()]
                if rows:
                    out.execute(insert(preference), rows)
                out.execute(insert(version).values(id=1, version=SCHEMA_VERSION))
        finally:
            target.dispose()
        return path.read_bytes()


def convert(column, value):
    """Check one untrusted value against the column it is going into."""
    if value is None:
        return None
    kind = column.type
    if isinstance(kind, Boolean):
        if value not in (0, 1):
            raise ValueError("bad boolean")
        return bool(value)
    if isinstance(kind, DateTime):
        return datetime.fromisoformat(str(value)).replace(tzinfo=None)
    if isinstance(kind, Integer):
        if not isinstance(value, int) or not -2**31 <= value < 2**31:
            raise ValueError("bad integer")
        return value
    if isinstance(kind, Numeric):
        number = Decimal(str(value))
        if not number.is_finite() or abs(number) > Decimal("9999999999.99"):
            raise ValueError("bad amount")
        return number.quantize(Decimal(".01"))
    if not isinstance(value, str) or len(value) > (kind.length if isinstance(kind, String) and kind.length else 20000):
        raise ValueError("bad text")
    return value


def check_formats(name, row, specs):
    """Reject values that would later break pages or the reminder worker."""
    for field, spec in specs.get(name, (None, None, {}))[2].items():
        if row.get(field):
            if spec["kind"] in ("date", "optional_date"):
                date.fromisoformat(row[field])
            elif spec["kind"] == "datetime-local":
                datetime.fromisoformat(row[field])
    if name == "planner_reminders":
        ZoneInfo(row["zone"])
        time.fromisoformat(row["active_start"])
        time.fromisoformat(row["active_end"])
        if row.get("clock_time"):
            time.fromisoformat(row["clock_time"])
        if row["repeat"] not in ("once", "daily", "interval") or not 1 <= row["interval"] <= 1440:
            raise ValueError("bad reminder")
    if name == "routine_templates":
        for item in json.loads(row["items"]):
            time.fromisoformat(item["start"])
            time.fromisoformat(item["end"] or "00:00")
            if set(item) != {"title", "category", "notes", "start", "end", "end_offset"} \
                    or not all(isinstance(item[k], str) for k in ("title", "category", "notes")) \
                    or not isinstance(item["end_offset"], int) or not 0 <= item["end_offset"] <= 366:
                raise ValueError("bad template")
        if set(row["weekdays"]) - set("0123456"):
            raise ValueError("bad template")
    if name == "planner_repeat_tasks":
        date.fromisoformat(row["next_day"])
    if name == "checkin":
        date.fromisoformat(row["day"])


def read_backup(db, path, specs):
    """Parse and validate the whole file before anything is changed."""
    tables = private_tables(db)
    required = set(specs) | {"checkin", "preference", "schema_version"}
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as source:
        source.row_factory = sqlite3.Row
        # Abort a crafted file that would keep the server busy.
        deadline = clock.monotonic() + READ_SECONDS
        source.set_progress_handler(lambda: clock.monotonic() > deadline, 10_000)
        # No single value in a real backup comes near this size.
        source.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1_000_000)
        source.execute("PRAGMA trusted_schema=OFF")
        # Before reading anything, keep only ordinary tables. Views and virtual
        # tables can hide queries that never finish.
        present = {r[0] for r in source.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND sql NOT LIKE 'CREATE VIRTUAL%'")}
        if not required <= present:
            raise ValueError("missing tables")
        # A generated column runs its expression when read, and one slow
        # function call cannot be interrupted, so refuse them outright.
        readable = {t.name for t in tables} | {"preference", "schema_version", "users"}
        for name in readable & present:
            if any(column[6] for column in source.execute(f'PRAGMA table_xinfo("{name}")')):
                raise ValueError("generated column")
        if "users" in present and source.execute("SELECT count(*) FROM users").fetchone()[0] > 1:
            # A whole server database would merge other people's records into this account.
            raise ValueError("database of several accounts")
        version = source.execute("SELECT version FROM schema_version WHERE id=1").fetchone()
        if not version or version[0] not in range(1, SCHEMA_VERSION + 1):
            raise ValueError("unsupported version")
        # integrity_check is deliberately not run: it evaluates expressions the file
        # defines, such as indexed ones. Damage surfaces when reading, and values are
        # validated below.
        data = {}
        for table in tables:
            data[table.name] = []
            if table.name not in present:
                continue
            columns = {r[1] for r in source.execute(f'PRAGMA table_info("{table.name}")')}
            expected = {c.name for c in table.columns} - {"user_id"}
            optional = set()
            if table.name == "tasks" and version[0] <= 2:
                optional.add("completed_on")
            if table.name == "planner_reminders" and version[0] <= 4:
                optional.add("clock_time")
            if not expected - optional <= columns:
                raise ValueError("missing columns")
            wanted = [c for c in table.columns if c.name in expected & columns]
            names = ",".join(f'"{c.name}"' for c in wanted)
            found = source.execute(f'SELECT {names} FROM "{table.name}" LIMIT {ROW_LIMIT + 1}').fetchall()
            if len(found) > ROW_LIMIT:
                raise ValueError("too many rows")
            for record in found:
                row = {c.name: convert(c, record[c.name]) for c in wanted}
                if "created" in row and row["created"] is None:
                    row["created"] = datetime.now()
                check_formats(table.name, row, specs)
                data[table.name].append(row)
        preferences = []
        for record in source.execute('SELECT "key", value FROM preference LIMIT 100'):
            key, value = record[0], record[1]
            if key not in PREFERENCE_KEYS or not isinstance(value, str) or len(value) > 2000:
                continue
            if key == "dashboard_widgets":
                widgets = json.loads(value)
                if not isinstance(widgets, list) or not all(isinstance(name, str) for name in widgets):
                    raise ValueError("bad widgets")
            preferences.append(dict(key=key, value=value))
    return data, preferences


def replace_records(db, user_id, data, preferences):
    """Swap one user's records in a single transaction."""
    tables = private_tables(db)
    stored_preferences = db.metadata.tables["user_preference"]
    operations = db.metadata.tables["user_operation"]
    revisions = db.metadata.tables["user_revision"]
    ids = {table.name: {} for table in tables}
    with db.engine.begin() as connection:
        for table in reversed(tables):
            connection.execute(delete(table).where(table.c.user_id == user_id))
        connection.execute(delete(stored_preferences).where(stored_preferences.c.user_id == user_id))
        connection.execute(delete(operations).where(operations.c.user_id == user_id))
        for table in tables:
            for source in data[table.name]:
                row = dict(source)
                old_id = row.pop("id")
                for column, parent in LINKS.get(table.name, {}).items():
                    if row.get(column) is not None:
                        if row[column] not in ids[parent]:
                            raise ValueError("broken reference")
                        row[column] = ids[parent][row[column]]
                if table.name == "planner_notices":
                    row["occurrence"] = f'{row["reminder_id"]}:{row["occurrence"].partition(":")[2]}'
                row["user_id"] = user_id
                ids[table.name][old_id] = connection.execute(insert(table).values(**row)).inserted_primary_key[0]
        for preference in preferences:
            connection.execute(insert(stored_preferences).values(user_id=user_id, **preference))
        connection.execute(revisions.update().where(revisions.c.user_id == user_id)
                           .values(version=revisions.c.version + 1))
