"""Local MyLife OS 0.2 application."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from contextlib import closing
from zoneinfo import ZoneInfo
import csv
import io
import json
import os
import sqlite3
import tempfile
import calendar

from flask import Flask, render_template, request, jsonify, redirect, url_for, send_file, send_from_directory, abort, g, has_request_context
from flask_sqlalchemy import SQLAlchemy
from werkzeug.exceptions import BadRequest, HTTPException

ROOT = Path(__file__).resolve().parent
app = Flask(__name__)
database_url = os.environ.get("DATABASE_URL") or "sqlite:///" + os.environ.get("MYLIFE_DATABASE", str(ROOT / "mylife_v03.db"))
if database_url.startswith("postgres://"):
    database_url = "postgresql+psycopg://" + database_url[len("postgres://"):]
elif database_url.startswith("postgresql://"):
    database_url = "postgresql+psycopg://" + database_url[len("postgresql://"):]
app.config.update(SQLALCHEMY_DATABASE_URI=database_url,
                  SQLALCHEMY_TRACK_MODIFICATIONS=False, MAX_CONTENT_LENGTH=16 * 1024 * 1024)
db = SQLAlchemy(app)

def wants_json():
    # The pages submit forms with fetch and read a JSON reply.
    return request.path.startswith("/api/") or request.method not in ("GET", "HEAD")

@app.errorhandler(HTTPException)
def http_error(error):
    if not wants_json():
        return error
    message = "Something went wrong. Your change was not saved." if error.code == 500 else error.description
    return jsonify(error=message), error.code

@app.errorhandler(OverflowError)
def number_too_large(error):
    db.session.rollback()
    return http_error(BadRequest("A number or date is out of range."))

@app.get("/sw.js")
def service_worker():
    return send_from_directory(app.static_folder, "sw.js", mimetype="application/javascript")

# Each field describes its label, input type and optional choices.
def field(label, kind="text", choices=None):
    return {"label": label, "kind": kind, "choices": choices}

D = field("Date", "date")
N = field("Notes", "textarea")
P = field("Priority", "select", ["Low", "Normal", "High"])
C = field("Category")
T = field("Title")
B = field("Completed", "checkbox")
M = field("Amount (₹)", "money")
SPECS = {
    "habits": ("Habits", "◉", {"name": field("Habit name"), "category": C, "kind": field("Type", "select", ["Positive", "Negative"])}),
    "tasks": ("Tasks", "✓", {"title": T, "category": C, "priority": P, "due": field("Due date", "optional_date"), "completed": B}),
    "expenses": ("Expenses", "₹", {"title": field("Description"), "amount": M, "category": C, "payment": field("Payment method"), "day": D, "notes": N}),
    "income": ("Income", "₹", {"title": field("Source"), "amount": M, "category": C, "day": D, "notes": N}),
    "budgets": ("Budgets", "₹", {"title": field("Month (YYYY-MM)", "month"), "amount": M}),
    "goals": ("Goals", "◎", {"title": T, "description": field("Description", "textarea"), "period": field("Period", "select", ["Daily", "Weekly", "Monthly", "Long-term"]), "start": field("Start date", "date"), "target": field("Target date", "date"), "priority": P, "progress": field("Progress (%)", "percent"), "status": field("Status", "select", ["Active", "Completed", "Archived"]), "milestones": field("Milestones", "textarea")}),
    "fitness": ("Fitness", "↗", {"title": field("Exercise"), "category": C, "sets": field("Sets", "number"), "reps": field("Repetitions", "number"), "minutes": field("Minutes", "number"), "day": D, "notes": N}),
    "nutrition": ("Nutrition", "♧", {"title": field("Meal"), "quantity": field("Food quantity"), "protein": field("Protein (g)", "number"), "water": field("Water (ml)", "number"), "day": D, "notes": N}),
    "study": ("Study", "▤", {"title": field("Subject"), "topic": field("Topic"), "minutes": field("Minutes", "number"), "completed": B, "day": D, "notes": N}),
    "sleep": ("Sleep", "☾", {"title": field("Sleep label"), "bed": field("Bedtime", "datetime-local"), "wake": field("Wake time", "datetime-local"), "day": D, "notes": N}),
    "mood": ("Mood", "♡", {"title": field("Mood", "select", ["Great", "Good", "Okay", "Low", "Difficult"]), "stress": field("Stress (1–5)", "rating"), "energy": field("Energy (1–5)", "rating"), "day": D, "notes": N}),
    "journal": ("Journal", "✎", {"title": T, "day": D, "notes": field("Journal entry", "textarea")}),
    "routine": ("Daily Routine", "◷", {"title": field("Activity"), "category": C, "start": field("Start", "datetime-local"), "end": field("End", "datetime-local"), "completed": B, "notes": N}),
}
NAV = [("dashboard", "Dashboard", "⌂"), ("habits", "Habits", "◉"), ("tasks", "Tasks", "✓"),
       ("finances", "Finances", "₹"), ("goals", "Goals", "◎"), ("analytics", "Analytics", "▥"),
       ("fitness", "Fitness", "↗"), ("nutrition", "Nutrition", "♧"), ("study", "Study", "▤"),
       ("sleep", "Sleep", "☾"), ("mood", "Mood & Journal", "♡"), ("routine", "Daily Routine", "◷"),
       ("settings", "Settings", "⚙")]
# Records that can be ticked off, and records that cover a span of time.
COMPLETABLE = ("tasks", "study", "routine")
DURATIONS = {"sleep": ("bed", "wake"), "routine": ("start", "end")}
WIDGETS = {"progress":"Daily progress", "habits":"Habit check-in", "priorities":"Priorities",
           "spending":"Recent spending", "actions":"Quick actions", "deadlines":"Upcoming deadlines",
           "activity":"Recent activity", "highlights":"Daily highlights"}

def selected_widgets():
    preference = db.session.get(Preference, "dashboard_widgets")
    return json.loads(preference.value) if preference else list(WIDGETS)
TABLES = {}
for key, (_, _, fields) in SPECS.items():
    columns = {"id": db.Column(db.Integer, primary_key=True),
               "created": db.Column(db.DateTime, default=datetime.now, nullable=False)}
    for name, spec in fields.items():
        kind = spec["kind"]
        typ = db.Boolean if kind == "checkbox" else db.Integer if kind in ("number", "percent", "rating") else db.Numeric(12, 2) if kind == "money" else db.Text
        columns[name] = db.Column(typ, nullable=True)
    if key == "tasks":
        columns["completed_on"] = db.Column(db.String(10))
    TABLES[key] = type(key.title() + "Entry", (db.Model,), {"__tablename__": key, **columns})

class Checkin(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    habit_id = db.Column(db.Integer, db.ForeignKey("habits.id"), nullable=False)
    day = db.Column(db.String(10), nullable=False)
    completed = db.Column(db.Boolean, nullable=False, default=True)
    __table_args__ = (db.UniqueConstraint("habit_id", "day"),)

class Preference(db.Model):
    key = db.Column(db.String(80), primary_key=True)
    value = db.Column(db.Text, nullable=False)

class SchemaVersion(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    version = db.Column(db.Integer, nullable=False)

class GoalProgress(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    goal_id = db.Column(db.Integer, db.ForeignKey("goals.id"), nullable=False)
    progress = db.Column(db.Integer, nullable=False)
    recorded = db.Column(db.DateTime, default=datetime.now, nullable=False)

class MobileOperation(db.Model):
    __tablename__ = "planner_mobile_operations"
    id = db.Column(db.String(80), primary_key=True)
    action = db.Column(db.String(20), nullable=False)
    task_id = db.Column(db.Integer, nullable=False)

class ChangeVersion(db.Model):
    __tablename__ = "change_version"
    id = db.Column(db.Integer, primary_key=True)
    version = db.Column(db.Integer, nullable=False, default=0)

def backup_before_migration():
    if db.engine.dialect.name != "sqlite":
        return
    filename = db.engine.url.database
    if not filename or filename == ":memory:":
        return
    source_path = Path(filename)
    if not source_path.exists() or source_path.stat().st_size == 0:
        return
    with closing(sqlite3.connect(source_path)) as source:
        has_version = source.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_version'").fetchone()
        version = source.execute("SELECT version FROM schema_version WHERE id=1").fetchone() if has_version else None
        if version and version[0] >= 5:
            return
        folder = source_path.parent / "backups"
        folder.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        target = folder / ("pre-migration-" + stamp + ".db")
        with closing(sqlite3.connect(target)) as saved:
            source.backup(saved)
            if saved.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise RuntimeError("The pre-migration backup could not be verified.")

def migrate():
    backup_before_migration()
    # Initial schema is created without replacing existing tables.
    db.create_all()
    if not db.session.get(SchemaVersion, 1):
        db.session.add(SchemaVersion(id=1, version=5))
        db.session.commit()
    elif db.session.get(SchemaVersion, 1).version == 1:
        # create_all has added the new goal progress table without changing existing rows.
        db.session.get(SchemaVersion, 1).version = 2
        db.session.commit()
    version = db.session.get(SchemaVersion, 1)
    if version.version == 2:
        if "completed_on" not in {c["name"] for c in db.inspect(db.engine).get_columns("tasks")}:
            with db.engine.begin() as connection:
                connection.execute(db.text("ALTER TABLE tasks ADD COLUMN completed_on VARCHAR(10)"))
        version.version = 3
        db.session.commit()
    if version.version == 3:
        # New version tracking is additive and does not rewrite existing records.
        version.version = 4
        db.session.commit()
    if version.version == 4:
        columns = {c["name"] for c in db.inspect(db.engine).get_columns("planner_reminders")}
        with db.engine.begin() as connection:
            if "clock_time" not in columns:
                connection.execute(db.text("ALTER TABLE planner_reminders ADD COLUMN clock_time VARCHAR(24)"))
            reminders = connection.execute(db.text("SELECT id, zone, next_at FROM planner_reminders WHERE clock_time IS NULL")).mappings().all()
            for reminder in reminders:
                stamp = reminder["next_at"]
                if isinstance(stamp, str):
                    stamp = datetime.fromisoformat(stamp)
                clock = stamp.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(reminder["zone"])).time().isoformat()
                connection.execute(db.text("UPDATE planner_reminders SET clock_time=:clock WHERE id=:id"),
                                   {"clock":clock, "id":reminder["id"]})
        version.version = 5
        db.session.commit()
    if not db.session.get(ChangeVersion, 1):
        db.session.add(ChangeVersion(id=1, version=0))
        db.session.commit()

def serialize(key, row):
    result = {"id": row.id, "created": row.created.isoformat()}
    for name in SPECS[key][2]:
        value = getattr(row, name)
        result[name] = float(value) if isinstance(value, Decimal) else value
    if key == "tasks":
        result["completed_on"] = row.completed_on
    return result

def rows(key):
    cache = g.setdefault("record_cache", {}) if has_request_context() else {}
    if key not in cache:
        cache[key] = [serialize(key, r) for r in TABLES[key].query.order_by(TABLES[key].id.desc()).all()]
    return [item.copy() for item in cache[key]]

def validate(key, data):
    out = {}
    for name, spec in SPECS[key][2].items():
        kind = spec["kind"]
        value = data.get(name, "")
        if kind == "checkbox":
            out[name] = value in (True, "true", "on", "1")
            continue
        value = str(value or "").strip()
        if len(value) > (10000 if kind == "textarea" else 250):
            raise ValueError(spec["label"] + " is too long.")
        if not value:
            if name == "title" or kind == "money" or (key == "habits" and name == "name"):
                raise ValueError(spec["label"] + " is required.")
            out[name] = None
            continue
        try:
            if kind in ("number", "percent", "rating"):
                value = int(value)
                if not 0 <= value <= (1440 if name == "minutes" else 100000) or (kind == "percent" and value > 100) or (kind == "rating" and not 1 <= value <= 5):
                    raise ValueError()
            elif kind == "money":
                value = Decimal(value)
                if not value.is_finite() or not 0 < value <= Decimal("9999999999.99"):
                    raise ValueError()
                value = value.quantize(Decimal(".01"))
            elif kind in ("date", "optional_date"):
                value = date.fromisoformat(value).isoformat()
            elif kind == "month":
                value = date.fromisoformat(value + "-01").strftime("%Y-%m")
            elif kind == "datetime-local":
                # Local clock times only: mixing in timezones breaks durations.
                if "T" not in value or value[4:5] != "-" or datetime.fromisoformat(value).tzinfo:
                    raise ValueError()
            elif kind == "select" and value not in spec["choices"]:
                raise ValueError()
        except (ValueError, InvalidOperation):
            if kind == "month":
                raise ValueError("Enter the month as YYYY-MM, such as 2026-12.")
            raise ValueError("Enter a valid " + spec["label"].lower() + ".")
        out[name] = value
    if key == "sleep" and out.get("bed") and out.get("wake"):
        if datetime.fromisoformat(out["wake"]) <= datetime.fromisoformat(out["bed"]):
            raise ValueError("Wake time must follow bedtime.")
        if datetime.fromisoformat(out["wake"]) - datetime.fromisoformat(out["bed"]) > timedelta(hours=24):
            raise ValueError("Sleep cannot be longer than 24 hours.")
    if key == "goals" and out.get("start") and out.get("target") and out["target"] < out["start"]:
        raise ValueError("Target date must not be before the start date.")
    if key == "routine" and out.get("start") and out.get("end"):
        if datetime.fromisoformat(out["end"]) <= datetime.fromisoformat(out["start"]):
            raise ValueError("End time must follow start time.")
    return out

@app.template_filter("shown")
def shown(value, kind):
    """Write a stored value the way a person would."""
    if kind == "checkbox":
        return "Yes" if value else "No"
    if kind == "money":
        return f"₹{value:,.2f}"
    try:
        if kind in ("date", "optional_date"):
            return date.fromisoformat(value).strftime("%d %b %Y")
        if kind == "datetime-local":
            return datetime.fromisoformat(value).strftime("%d %b %Y, %H:%M")
    except ValueError:
        pass
    return value

def span_minutes(row, first, last):
    try:
        return int((datetime.fromisoformat(row[last]) - datetime.fromisoformat(row[first])).total_seconds() / 60)
    except (KeyError, TypeError, ValueError):
        return 0

def duration_text(key, row):
    minutes = span_minutes(row, *DURATIONS[key]) if key in DURATIONS else 0
    if minutes <= 0:
        return ""
    hours, rest = divmod(minutes, 60)
    return " ".join(part for part in (f"{hours} h" if hours else "", f"{rest} min" if rest else "") if part)

@app.context_processor
def common():
    preference = db.session.get(Preference, "name")
    revision = db.session.get(ChangeVersion, 1)
    return dict(nav=NAV, today=date.today().isoformat(), specs=SPECS,
                display_name=preference.value if preference else "",
                revision=revision.version if revision else 0)

@app.get("/api/v1/revision")
def current_revision():
    return jsonify(version=db.session.get(ChangeVersion, 1).version)

def overview():
    day = date.today().isoformat()
    habits = rows("habits")
    checks = {(c.habit_id, c.day): c.completed for c in Checkin.query.all()}
    for h in habits:
        h["checked"] = checks.get((h["id"], day), False)
        cursor = date.today()
        if not checks.get((h["id"], cursor.isoformat()), False):
            cursor -= timedelta(days=1)
        streak = 0
        while checks.get((h["id"], cursor.isoformat()), False):
            streak += 1
            cursor -= timedelta(days=1)
        h["streak"] = streak
        history = [(d, v) for (hid, d), v in checks.items() if hid == h["id"] and d <= day]
        start = min([h["created"][:10]] + [d for d, _ in history])
        days = max(1, (date.today() - date.fromisoformat(start)).days + 1)
        h["rate"] = round(sum(v for _, v in history) * 100 / days)
    tasks = rows("tasks")
    expenses = rows("expenses")
    week = (date.today() - timedelta(days=6)).isoformat()
    weekly = sum(e["amount"] or 0 for e in expenses if week <= (e["day"] or "") <= day)
    daily_tasks = [t for t in tasks if t["completed_on"] == day or t["due"] == day
                   or (not t["due"] and t["created"][:10] == day)]
    done = sum(bool(t["completed"]) for t in daily_tasks)
    checked = sum(h["checked"] for h in habits)
    total = len(daily_tasks) + len(habits)
    upcoming = sorted((t for t in tasks if not t["completed"] and t["due"] and t["due"] >= day),
                      key=lambda t: t["due"])[:5]
    recent = []
    for key in ("tasks", "expenses", "income", "goals", "fitness", "nutrition",
                "study", "sleep", "mood", "journal", "routine"):
        for item in rows(key)[:5]:
            recent.append(dict(label=item.get("title") or key.title(), kind=key,
                               created=item["created"]))
    recent.sort(key=lambda item: item["created"], reverse=True)
    highlights = {}
    for label, key in (("Fitness sessions", "fitness"), ("Meals logged", "nutrition"),
                       ("Study sessions", "study"), ("Sleep logs", "sleep"), ("Mood logs", "mood")):
        highlights[label] = sum(r.get("day") == day for r in rows(key))
    highlights["Active goals"] = sum(r.get("status") == "Active" for r in rows("goals"))
    rank = {"High": 0, "Normal": 1, "Low": 2}
    priorities = sorted((t for t in tasks if not t["completed"]),
                        key=lambda t: (rank.get(t["priority"], 1), t["due"] or "9999-12-31"))[:8]
    return dict(habits=habits, tasks=tasks, priorities=priorities, expenses=expenses, checks=checks,
                done=done, checked=checked, weekly=weekly, upcoming=upcoming,
                recent=recent[:6], highlights=highlights, daily_tasks=len(daily_tasks), streak=max((h["streak"] for h in habits), default=0),
                progress=round((done + checked) * 100 / total) if total else 0)

@app.get("/")
def dashboard():
    return render_template("dashboard.html", page="dashboard", data=overview(), widgets=selected_widgets())

@app.post("/dashboard-widgets")
def dashboard_widgets():
    choices = [key for key in request.form.getlist("widgets") if key in WIDGETS]
    preference = db.session.get(Preference, "dashboard_widgets") or Preference(key="dashboard_widgets")
    preference.value = json.dumps(choices)
    db.session.add(preference)
    db.session.commit()
    return jsonify(ok=True)

@app.get("/health")
def health():
    return jsonify(application="MyLife OS 0.3")

@app.get("/page/<section>")
def page(section):
    if section not in dict((k, True) for k, _, _ in NAV):
        abort(404)
    if section == "dashboard":
        return redirect(url_for("dashboard"))
    if section == "settings":
            return render_template("settings.html", page=section, name=Preference.query.filter_by(key="name").first(),
                                   widget_options=WIDGETS, widgets=selected_widgets())
    if section == "analytics":
        period = request.args.get("period", "weekly")
        if period not in ("daily", "weekly", "monthly", "yearly"):
            period = "weekly"
        length = {"daily": 1, "weekly": 7, "monthly": 30, "yearly": 365}[period]
        start = date.today() - timedelta(days=length-1)
        buckets = []
        checkins = [(c.day, c.completed) for c in Checkin.query.all()]
        goal_history = [(p.goal_id, p.recorded.date().isoformat(), p.progress)
                        for p in GoalProgress.query.order_by(GoalProgress.recorded, GoalProgress.id)]
        count = length if length <= 30 else 12
        for i in range(count):
            if length <= 30:
                d = start + timedelta(days=i)
                lo, hi, label = d.isoformat(), d.isoformat(), d.strftime("%d %b")
            else:
                lo_d = date.today().replace(day=1)
                for _ in range(11-i):
                    lo_d = (lo_d - timedelta(days=1)).replace(day=1)
                hi_d = (lo_d.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
                lo, hi, label = lo_d.isoformat(), hi_d.isoformat(), lo_d.strftime("%b %y")
            def matching(key):
                return [r for r in rows(key) if lo <= (r.get("day") or r.get("start") or "")[:10] <= hi]
            latest_goals = {}
            for goal_id, recorded_day, progress in goal_history:
                if recorded_day <= hi:
                    latest_goals[goal_id] = progress
            buckets.append(dict(label=label, expenses=sum(r["amount"] or 0 for r in matching("expenses")),
                income=sum(r["amount"] or 0 for r in matching("income")),
                study=sum(r["minutes"] or 0 for r in matching("study")),
                fitness=sum(r["minutes"] or 0 for r in matching("fitness")),
                habits=sum(bool(done) for day, done in checkins if lo <= day <= hi),
                sleep=sum(sleep_minutes(r) for r in matching("sleep")),
                tasks=sum(bool(r["completed"]) for r in rows("tasks") if lo <= (r["completed_on"] or "") <= hi),
                goals=sum(latest_goals.values())))
        return render_template("analytics.html", page=section, buckets=buckets, period=period)
    keys = ["expenses", "income", "budgets"] if section == "finances" else ["mood", "journal"] if section == "mood" else [section]
    groups = []
    q = request.args.get("q", "").lower()
    day_filter = request.args.get("day", "")
    status = request.args.get("status", "")
    for key in keys:
        records = rows(key)
        if key == "habits":
            info = {h["id"]: h for h in overview()["habits"]}
            for r in records:
                r.update(checked=info[r["id"]]["checked"], streak=info[r["id"]]["streak"], rate=info[r["id"]]["rate"])
        if q:
            records = [r for r in records if q in str(r).lower()]
        if day_filter:
            records = [r for r in records if (r.get("day") or r.get("due") or r.get("start") or "")[:10] == day_filter]
        if key == "tasks" and status in ("pending", "completed", "overdue"):
            records = [r for r in records if
                       (status == "completed" and r["completed"]) or
                       (status == "pending" and not r["completed"]) or
                       (status == "overdue" and not r["completed"] and r["due"] and r["due"] < date.today().isoformat())]
        for r in records:
            r["duration"] = duration_text(key, r)
        groups.append(dict(key=key, completable=key in COMPLETABLE, title=SPECS[key][0], fields=SPECS[key][2], records=records))
    mood_calendar = None
    if section == "mood":
        try:
            first = date.fromisoformat(request.args.get("month", date.today().strftime("%Y-%m")) + "-01")
        except ValueError:
            first = date.today().replace(day=1)
        previous = (first - timedelta(days=1)).strftime("%Y-%m") if first.year > 1 or first.month > 1 else first.strftime("%Y-%m")
        following = (first + timedelta(days=32)).replace(day=1).strftime("%Y-%m") if first.year < 9999 else first.strftime("%Y-%m")
        counts = {}
        for item in rows("mood") + rows("journal"):
            if item.get("day"):
                counts[item["day"]] = counts.get(item["day"], 0) + 1
        mood_calendar = dict(first=first, previous=previous, following=following, counts=counts,
                             weeks=calendar.monthcalendar(first.year, first.month))
    return render_template("module.html", page=section, groups=groups, q=q, day_filter=day_filter,
                           status=status, summary=module_summary(section), mood_calendar=mood_calendar)

def module_summary(section):
    today = date.today()
    month = today.strftime("%Y-%m")
    year = today.strftime("%Y")
    week_start = (today - timedelta(days=6)).isoformat()
    if section == "finances":
        expenses, income, budgets = rows("expenses"), rows("income"), rows("budgets")
        def total(items, prefix):
            return round(sum(r["amount"] or 0 for r in items if (r["day"] or "").startswith(prefix)), 2)
        spent, earned = total(expenses, month), total(income, month)
        budget = sum(b["amount"] or 0 for b in budgets if b["title"] == month)
        return [("Month income", f"₹{earned:.2f}"), ("Month expenses", f"₹{spent:.2f}"),
                ("Month balance", f"₹{earned-spent:.2f}"), ("Budget remaining", f"₹{budget-spent:.2f}" if budget else "No budget"),
                ("Year income", f"₹{total(income, year):.2f}"), ("Year expenses", f"₹{total(expenses, year):.2f}")]
    if section == "habits":
        checks = Checkin.query.all()
        weekly = [c for c in checks if week_start <= c.day <= today.isoformat()]
        monthly = [c for c in checks if c.day.startswith(month)]
        return [("Habits", len(rows("habits"))), ("7-day check-ins", sum(c.completed for c in weekly)),
                ("Month check-ins", sum(c.completed for c in monthly))]
    if section in ("fitness", "study", "sleep", "routine"):
        items = rows(section)
        if section in ("fitness", "study"):
            minutes = sum(r["minutes"] or 0 for r in items if week_start <= (r["day"] or "") <= today.isoformat())
        elif section == "sleep":
            minutes = sum(sleep_minutes(r) for r in items if week_start <= (r["day"] or "") <= today.isoformat())
        else:
            minutes = sum(int((datetime.fromisoformat(r["end"]) - datetime.fromisoformat(r["start"])).total_seconds()/60)
                          for r in items if r["start"] and r["end"] and week_start <= r["start"][:10] <= today.isoformat())
        return [("Records", len(items)), ("Last 7 days · minutes", minutes)]
    if section == "goals":
        active = [r for r in rows("goals") if r["status"] == "Active"]
        average = round(sum(r["progress"] or 0 for r in active) / len(active)) if active else 0
        return [("Active goals", len(active)), ("Average progress", f"{average}%"),
                ("Completed", sum(r["status"] == "Completed" for r in rows("goals")))]
    if section == "nutrition":
        meals = [r for r in rows("nutrition") if r["day"] == today.isoformat()]
        return [("Meals today", len(meals)), ("Protein today", f"{sum(r['protein'] or 0 for r in meals)} g"),
                ("Water with meals", f"{sum(r['water'] or 0 for r in meals)} ml")]
    if section == "mood":
        recent = [r for r in rows("mood") if week_start <= (r["day"] or "") <= today.isoformat()]
        def average(name):
            values = [r[name] for r in recent if r[name]]
            return f"{sum(values) / len(values):.1f} / 5" if values else "No entries"
        return [("Entries · 7 days", len(recent)), ("Average stress", average("stress")),
                ("Average energy", average("energy"))]
    if section == "tasks":
        items = rows("tasks")
        return [("Pending", sum(not r["completed"] for r in items)),
                ("Completed", sum(bool(r["completed"]) for r in items)),
                ("Overdue", sum(not r["completed"] and bool(r["due"]) and r["due"] < today.isoformat() for r in items))]
    return []

def begin_record_write():
    connection = db.session.connection()
    if connection.dialect.name == "sqlite" and not connection.connection.driver_connection.in_transaction:
        connection.exec_driver_sql("BEGIN IMMEDIATE")

def matches_form_snapshot(key, row):
    if not request.form.get("_expected"):
        return True
    try:
        expected = json.loads(request.form["_expected"])
    except ValueError:
        return False
    return isinstance(expected, dict) and all(expected.get(k) == v for k, v in serialize(key, row).items())

def check_single_budget(key, values, ident):
    """Two budgets for one month would be added together without notice."""
    if key == "budgets":
        model = TABLES[key]
        same = model.query.filter_by(title=values["title"])
        if ident:
            same = same.filter(model.id != ident)
        if same.first():
            raise ValueError("A budget for that month already exists. Edit it instead.")

def sleep_minutes(row):
    if row.get("bed") and row.get("wake"):
        return int((datetime.fromisoformat(row["wake"]) - datetime.fromisoformat(row["bed"])).total_seconds() / 60)
    return 0

@app.post("/record/<key>")
@app.post("/record/<key>/<int:ident>")
def save(key, ident=None):
    if key not in TABLES:
        abort(404)
    model = TABLES[key]
    if ident:
        begin_record_write()
    row = model.query.filter_by(id=ident).with_for_update().first() if ident else model()
    if row is None:
        abort(404)
    if ident and not matches_form_snapshot(key, row):
        return jsonify(error="This record changed elsewhere. Reopen it before saving."), 409
    try:
        values = validate(key, request.form)
        check_single_budget(key, values, ident)
    except ValueError as e:
        return jsonify(error=str(e)), 400
    store_values(key, row, values)
    return jsonify(ok=True)

@app.post("/complete/<key>/<int:ident>")
def toggle_complete(key, ident):
    """Tick a record off, or undo it, without opening the form."""
    if key not in COMPLETABLE:
        abort(404)
    begin_record_write()
    row = TABLES[key].query.filter_by(id=ident).with_for_update().first()
    if row is None:
        abort(404)
    if not matches_form_snapshot(key, row):
        return jsonify(error="This record changed elsewhere. Reload the page and try again."), 409
    store_values(key, row, {"completed": not row.completed})
    return jsonify(ok=True)

def store_values(key, row, values, commit=True):
    is_new = row.id is None
    old_progress = row.progress if key == "goals" else None
    for name, value in values.items():
        setattr(row, name, value)
    if key == "tasks":
        if row.completed and not row.completed_on:
            row.completed_on = date.today().isoformat()
        elif not row.completed:
            row.completed_on = None
    db.session.add(row)
    if key == "goals" and (is_new or old_progress != values.get("progress")):
        db.session.flush()
        db.session.add(GoalProgress(goal_id=row.id, progress=values.get("progress") or 0))
    if commit:
        db.session.commit()

@app.post("/delete/<key>/<int:ident>")
def delete(key, ident):
    if key not in TABLES:
        abort(404)
    begin_record_write()
    row = TABLES[key].query.filter_by(id=ident).with_for_update().first()
    if not row:
        abort(404)
    if not matches_form_snapshot(key, row):
        return jsonify(error="This record changed elsewhere. Reopen it before deleting."), 409
    remove_record(key, row)
    return jsonify(ok=True)

def remove_record(key, row, commit=True):
    ident = row.id
    if key == "habits":
        Checkin.query.filter_by(habit_id=ident).delete()
    if key == "goals":
        GoalProgress.query.filter_by(goal_id=ident).delete()
    db.session.delete(row)
    if commit:
        db.session.commit()

@app.get("/api/v1/record-types")
def record_types():
    return jsonify({key: {"label": spec[0], "fields": spec[2]} for key, spec in SPECS.items()})

@app.get("/api/v1/records/<key>")
def api_records(key):
    if key not in TABLES:
        return jsonify(error="Unknown record type."), 404
    return jsonify(rows(key))

@app.post("/api/v1/records/<key>")
@app.post("/api/v1/records/<key>/<int:ident>")
def api_write_record(key, ident=None):
    if key not in TABLES:
        return jsonify(error="Unknown record type."), 404
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("values", {}), dict):
        return jsonify(error="Enter valid record values."), 400
    operation = data.get("operation_id")
    if not isinstance(operation, str) or not 1 <= len(operation) <= 80:
        return jsonify(error="An operation identifier is required."), 400
    action = "delete" if data.get("delete") is True else "update" if ident else "create"
    if action == "delete" and not ident:
        return jsonify(error="Choose a record to delete."), 400
    action_key = key + ":" + action
    begin_record_write()
    previous = db.session.get(MobileOperation, operation)
    if previous:
        if previous.action != action_key or (ident and previous.task_id != ident):
            return jsonify(error="Operation conflict."), 409
        current = db.session.get(TABLES[key], previous.task_id) if action != "delete" else None
        return jsonify(id=previous.task_id, record=serialize(key, current) if current else None)
    model = TABLES[key]
    row = model.query.filter_by(id=ident).with_for_update().first() if ident else model()
    if row is None:
        return jsonify(error="Record not found."), 404
    if ident and data.get("expected") != serialize(key, row):
        return jsonify(error="Record changed on the server. Review the current version.",
                       current=serialize(key, row)), 409
    try:
        values = validate(key, data.get("values", {})) if action != "delete" else None
        if values:
            check_single_budget(key, values, ident)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    if action == "delete":
        record_id = row.id
        remove_record(key, row, commit=False)
    else:
        store_values(key, row, values, commit=False)
        db.session.flush()
        record_id = row.id
    db.session.add(MobileOperation(id=operation, action=action_key, task_id=record_id))
    db.session.commit()
    return jsonify(id=record_id, record=serialize(key, row) if action != "delete" else None)

@app.get("/api/v1/checkins")
def api_checkins():
    return jsonify([dict(id=c.id, habit_id=c.habit_id, day=c.day, completed=c.completed)
                    for c in Checkin.query.order_by(Checkin.id.desc())])

@app.post("/api/v1/checkins")
def api_save_checkin():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Enter a valid check-in."), 400
    operation = data.get("operation_id")
    if not isinstance(operation, str) or not 1 <= len(operation) <= 80:
        return jsonify(error="An operation identifier is required."), 400
    previous = db.session.get(MobileOperation, operation)
    if previous:
        if previous.action != "checkin:save":
            return jsonify(error="Operation conflict."), 409
        row = db.session.get(Checkin, previous.task_id)
        return jsonify(id=previous.task_id, record=dict(id=row.id, habit_id=row.habit_id, day=row.day,
                       completed=row.completed) if row else None)
    try:
        habit_id = int(data["habit_id"])
        day = date.fromisoformat(data["day"]).isoformat()
        if not isinstance(data["completed"], bool):
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        return jsonify(error="Enter a valid check-in."), 400
    if not db.session.get(TABLES["habits"], habit_id):
        return jsonify(error="Habit not found."), 404
    row = Checkin.query.filter_by(habit_id=habit_id, day=day).with_for_update().first()
    if data.get("expected") != (row.completed if row else None):
        return jsonify(error="Check-in changed on the server. Review the current version."), 409
    if not row:
        row = Checkin(habit_id=habit_id, day=day)
        db.session.add(row)
    row.completed = data["completed"]
    db.session.flush()
    db.session.add(MobileOperation(id=operation, action="checkin:save", task_id=row.id))
    db.session.commit()
    return jsonify(id=row.id, record=dict(id=row.id, habit_id=row.habit_id, day=row.day, completed=row.completed))

def settings_snapshot():
    name = db.session.get(Preference, "name")
    return dict(id=1, name=name.value if name else "", widgets=selected_widgets())

@app.get("/api/v1/settings")
def api_settings():
    return jsonify(**settings_snapshot(), widget_options=WIDGETS)

@app.post("/api/v1/settings")
def api_save_settings():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Enter valid settings."), 400
    operation = data.get("operation_id")
    if not isinstance(operation, str) or not 1 <= len(operation) <= 80:
        return jsonify(error="An operation identifier is required."), 400
    previous = db.session.get(MobileOperation, operation)
    if previous:
        if previous.action != "settings:save":
            return jsonify(error="Operation conflict."), 409
        return jsonify(id=1, record=settings_snapshot())
    if data.get("expected") != settings_snapshot():
        return jsonify(error="Settings changed on the server. Review the current version."), 409
    values = data.get("values", {})
    if not isinstance(values, dict) or not isinstance(values.get("widgets", []), list):
        return jsonify(error="Enter valid settings."), 400
    for key, value in (("name", str(values.get("name", ""))[:60]),
                       ("dashboard_widgets", json.dumps([w for w in values.get("widgets", []) if isinstance(w, str) and w in WIDGETS]))):
        row = db.session.get(Preference, key) or Preference(key=key)
        row.value = value
        db.session.add(row)
    db.session.add(MobileOperation(id=operation, action="settings:save", task_id=1))
    db.session.commit()
    return jsonify(id=1, record=settings_snapshot())

@app.post("/check/<int:ident>")
def check(ident):
    if not db.session.get(TABLES["habits"], ident):
        abort(404)
    day = request.form.get("day", date.today().isoformat())
    try:
        date.fromisoformat(day)
    except ValueError:
        return jsonify(error="Invalid date."), 400
    record = Checkin.query.filter_by(habit_id=ident, day=day).first()
    if record is None:
        record = Checkin(habit_id=ident, day=day, completed=True)
        db.session.add(record)
    else:
        record.completed = not record.completed
    db.session.commit()
    return jsonify(ok=True)

@app.get("/history/<int:ident>")
def history(ident):
    return jsonify([dict(day=c.day, completed=c.completed) for c in Checkin.query.filter_by(habit_id=ident).order_by(Checkin.day.desc())])

@app.get("/goal-history/<int:ident>")
def goal_history(ident):
    return jsonify([dict(day=p.recorded.isoformat(), progress=p.progress)
                    for p in GoalProgress.query.filter_by(goal_id=ident).order_by(GoalProgress.id.desc())])

@app.post("/preferences")
def preferences():
    name = request.form.get("name", "").strip()[:60] or "there"
    p = db.session.get(Preference, "name") or Preference(key="name")
    p.value = name
    db.session.add(p)
    db.session.commit()
    return jsonify(ok=True)

@app.get("/backup")
def backup():
    if db.engine.dialect.name != "sqlite":
        return jsonify(error="SQLite backup is available in local mode only."), 501
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        target = Path(temp) / "backup.db"
        with closing(sqlite3.connect(db.engine.url.database)) as src, closing(sqlite3.connect(target)) as dst:
            src.backup(dst)
        content = target.read_bytes()
    return send_file(io.BytesIO(content), as_attachment=True, download_name="mylife-v03-backup.db")

@app.post("/restore")
def restore():
    if db.engine.dialect.name != "sqlite":
        return jsonify(error="SQLite restore is available in local mode only."), 501
    upload = request.files.get("backup")
    if not upload:
        return jsonify(error="Choose a backup file."), 400
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        target = Path(temp) / "restore.db"
        upload.save(target)
        try:
            with closing(sqlite3.connect(target)) as source:
                version = source.execute("SELECT version FROM schema_version WHERE id=1").fetchone()
                if version not in ((1,), (2,), (3,), (4,), (5,)) or source.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                    raise ValueError()
                present = {r[0] for r in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                required = {model.__tablename__ for model in TABLES.values()}
                required.update((Checkin.__tablename__, Preference.__tablename__, SchemaVersion.__tablename__))
                if not required <= present:
                    raise ValueError()
                for name in present & set(db.metadata.tables):
                    columns = {r[1] for r in source.execute(f'PRAGMA table_info("{name}")')}
                    expected = set(db.metadata.tables[name].columns.keys())
                    if name == "tasks" and version[0] <= 2:
                        expected.discard("completed_on")
                    if name == "planner_reminders" and version[0] <= 4:
                        expected.discard("clock_time")
                    if not expected <= columns:
                        raise ValueError()
                if source.execute("PRAGMA foreign_key_check").fetchone():
                    raise ValueError()
                # Preserve the current database before replacing its contents.
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                folder = Path(db.engine.url.database).parent / "backups"
                folder.mkdir(exist_ok=True)
                db.session.remove()
                db.engine.dispose()
                backup_path = folder / (stamp + ".db")
                with closing(sqlite3.connect(db.engine.url.database)) as current, closing(sqlite3.connect(backup_path)) as saved:
                    current.backup(saved)
                    source.backup(current)
            db.session.remove()
            db.engine.dispose()
            try:
                migrate()
            except Exception:
                db.session.remove()
                db.engine.dispose()
                with closing(sqlite3.connect(backup_path)) as saved, closing(sqlite3.connect(db.engine.url.database)) as current:
                    saved.backup(current)
                app.logger.exception("Restore migration failed; previous database restored")
                return jsonify(error="Restore failed. The previous database was restored."), 400
        except (sqlite3.Error, ValueError):
            return jsonify(error="This is not a valid version 0.2 backup."), 400
    return jsonify(ok=True)

@app.get("/export")
def export():
    data = {k: rows(k) for k in TABLES}
    data["checkins"] = [dict(id=r.id, habit_id=r.habit_id, day=r.day, completed=r.completed)
                        for r in Checkin.query.order_by(Checkin.id)]
    data["goal_progress"] = [dict(id=r.id, goal_id=r.goal_id, progress=r.progress,
                                  recorded=r.recorded.isoformat()) for r in GoalProgress.query.order_by(GoalProgress.id)]
    data["preferences"] = [dict(key=r.key, value=r.value) for r in Preference.query.order_by(Preference.key)]
    data["schema_version"] = [dict(id=r.id, version=r.version) for r in SchemaVersion.query.order_by(SchemaVersion.id)]
    data.update(export_planner())
    return send_file(io.BytesIO(json.dumps(data, indent=2).encode()),
                     as_attachment=True, download_name="mylife-v03.json", mimetype="application/json")

@app.get("/export/finances.csv")
def export_finances_csv():
    """Download expenses, income and budgets as a spreadsheet-friendly CSV."""
    try:
        start = date.fromisoformat(request.args["start"]) if request.args.get("start") else None
        end = date.fromisoformat(request.args["end"]) if request.args.get("end") else None
    except ValueError:
        abort(400, description="Enter valid start and end dates.")
    if start and end and start > end:
        abort(400, description="The start date must not be after the end date.")

    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("record_type", "id", "title", "amount", "category", "payment", "day", "notes"))

    def safe_text(value):
        if value is None:
            return ""
        value = str(value)
        trimmed = value.lstrip(" \t\r\n")
        if value.startswith(("\t", "\r", "\n")) or trimmed.startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    def transaction_in_range(row):
        if start is None and end is None:
            return True
        try:
            day = date.fromisoformat(row.get("day") or "")
        except ValueError:
            return False
        return (start is None or day >= start) and (end is None or day <= end)

    def budget_in_range(row):
        month = row.get("title") or ""
        if len(month) != 7 or month[4] != "-":
            return start is None and end is None
        if start and month < start.strftime("%Y-%m"):
            return False
        if end and month > end.strftime("%Y-%m"):
            return False
        return True

    for key, kind in (("expenses", "Expense"), ("income", "Income"), ("budgets", "Budget")):
        for row in rows(key):
            if key == "budgets":
                if not budget_in_range(row):
                    continue
            elif not transaction_in_range(row):
                continue
            amount = "" if row.get("amount") is None else f"{row['amount']:.2f}"
            writer.writerow((kind, row["id"], safe_text(row.get("title")), amount,
                             safe_text(row.get("category")), safe_text(row.get("payment")),
                             safe_text(row.get("day")), safe_text(row.get("notes"))))

    content = output.getvalue().encode("utf-8-sig")
    return send_file(io.BytesIO(content), as_attachment=True,
                     download_name="mylife-v03-finances.csv", mimetype="text/csv")

from planner import register_planner
app.extensions["mobile_operation_model"] = MobileOperation
export_planner = register_planner(app, db, TABLES)

with app.app_context():
    migrate()

from sqlalchemy import event

@event.listens_for(db.session.session_factory, "before_flush")
def record_revision(session, context, instances):
    changed = session.new or session.deleted or any(session.is_modified(row) for row in session.dirty)
    if changed and not session.info.get("revision_bumped"):
        session.connection().execute(ChangeVersion.__table__.update().where(ChangeVersion.id == 1)
                                     .values(version=ChangeVersion.version + 1))
        session.info["revision_bumped"] = True

@event.listens_for(db.session.session_factory, "after_transaction_end")
def clear_revision_flag(session, transaction):
    if transaction.parent is None:
        session.info.pop("revision_bumped", None)

if __name__ == "__main__":
    from planner import start_planner_worker
    worker = start_planner_worker(app)
    try:
        app.run(host=os.environ.get("MYLIFE_HOST", "127.0.0.1"), port=int(os.environ.get("MYLIFE_PORT", "5052")), debug=False)
    finally:
        worker.set()


