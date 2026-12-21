"""Local MyLife OS 0.2 application."""
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from contextlib import closing
import csv
import io
import json
import os
import sqlite3
import tempfile
import calendar

from flask import Flask, render_template, request, jsonify, redirect, url_for, send_file, send_from_directory, abort
from flask_sqlalchemy import SQLAlchemy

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
    "budgets": ("Budgets", "₹", {"title": field("Month (YYYY-MM)"), "amount": M}),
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

def migrate():
    # Initial schema is created without replacing existing tables.
    db.create_all()
    if not db.session.get(SchemaVersion, 1):
        db.session.add(SchemaVersion(id=1, version=3))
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

def serialize(key, row):
    result = {"id": row.id, "created": row.created.isoformat()}
    for name in SPECS[key][2]:
        value = getattr(row, name)
        result[name] = float(value) if isinstance(value, Decimal) else value
    if key == "tasks":
        result["completed_on"] = row.completed_on
    return result

def rows(key):
    return [serialize(key, r) for r in TABLES[key].query.order_by(TABLES[key].id.desc()).all()]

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
            if name == "title" or (key == "habits" and name == "name"):
                raise ValueError(spec["label"] + " is required.")
            out[name] = None
            continue
        try:
            if kind in ("number", "percent", "rating"):
                value = int(value)
                if value < 0 or (kind == "percent" and value > 100) or (kind == "rating" and not 1 <= value <= 5):
                    raise ValueError()
            elif kind == "money":
                value = Decimal(value)
                if not value.is_finite() or not 0 < value <= Decimal("9999999999.99"):
                    raise ValueError()
                value = value.quantize(Decimal(".01"))
            elif kind in ("date", "optional_date"):
                date.fromisoformat(value)
            elif kind == "datetime-local":
                datetime.fromisoformat(value)
            elif kind == "select" and value not in spec["choices"]:
                raise ValueError()
        except (ValueError, InvalidOperation):
            raise ValueError("Enter a valid " + spec["label"].lower() + ".")
        out[name] = value
    if key == "sleep" and out.get("bed") and out.get("wake"):
        if datetime.fromisoformat(out["wake"]) <= datetime.fromisoformat(out["bed"]):
            raise ValueError("Wake time must follow bedtime.")
    if key == "routine" and out.get("start") and out.get("end"):
        if datetime.fromisoformat(out["end"]) <= datetime.fromisoformat(out["start"]):
            raise ValueError("End time must follow start time.")
    return out

@app.context_processor
def common():
    preference = db.session.get(Preference, "name")
    return dict(nav=NAV, today=date.today().isoformat(), specs=SPECS,
                display_name=preference.value if preference else "")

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
        history = [(d, v) for (hid, d), v in checks.items() if hid == h["id"]]
        start = min([h["created"][:10]] + [d for d, _ in history])
        days = max(1, (date.today() - date.fromisoformat(start)).days + 1)
        h["rate"] = round(sum(v for _, v in history) * 100 / days)
    tasks = rows("tasks")
    expenses = rows("expenses")
    week = (date.today() - timedelta(days=6)).isoformat()
    weekly = sum(e["amount"] or 0 for e in expenses if week <= (e["day"] or "") <= day)
    daily_tasks = [t for t in tasks if not t["completed"] or t["completed_on"] == day]
    done = sum(bool(t["completed"]) for t in daily_tasks)
    checked = sum(h["checked"] for h in habits)
    total = len(daily_tasks) + len(habits)
    upcoming = sorted((t for t in tasks if not t["completed"] and t["due"]),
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
    return dict(habits=habits, tasks=tasks, expenses=expenses, checks=checks,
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
            buckets.append(dict(label=label, expenses=sum(r["amount"] or 0 for r in matching("expenses")),
                income=sum(r["amount"] or 0 for r in matching("income")),
                study=sum(r["minutes"] or 0 for r in matching("study")),
                fitness=sum(r["minutes"] or 0 for r in matching("fitness")),
                habits=Checkin.query.filter(Checkin.day >= lo, Checkin.day <= hi, Checkin.completed == True).count(),
                sleep=sum(sleep_minutes(r) for r in matching("sleep")),
                tasks=sum(bool(r["completed"]) for r in rows("tasks") if lo <= (r["completed_on"] or "") <= hi),
                goals=sum(r["progress"] or 0 for r in matching("goals"))))
        return render_template("analytics.html", page=section, buckets=buckets, period=period, data=overview())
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
        groups.append(dict(key=key, title=SPECS[key][0], fields=SPECS[key][2], records=records))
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
    if section == "tasks":
        items = rows("tasks")
        return [("Pending", sum(not r["completed"] for r in items)),
                ("Completed", sum(bool(r["completed"]) for r in items)),
                ("Overdue", sum(not r["completed"] and bool(r["due"]) and r["due"] < today.isoformat() for r in items))]
    return []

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
    row = db.session.get(model, ident) if ident else model()
    if row is None:
        abort(404)
    try:
        values = validate(key, request.form)
    except ValueError as e:
        return jsonify(error=str(e)), 400
    for name, value in values.items():
        setattr(row, name, value)
    if key == "tasks":
        if row.completed and not row.completed_on:
            row.completed_on = date.today().isoformat()
        elif not row.completed:
            row.completed_on = None
    db.session.add(row)
    if key == "goals":
        db.session.flush()
        db.session.add(GoalProgress(goal_id=row.id, progress=values.get("progress") or 0))
    db.session.commit()
    return jsonify(ok=True)

@app.post("/delete/<key>/<int:ident>")
def delete(key, ident):
    if key not in TABLES:
        abort(404)
    row = db.session.get(TABLES[key], ident)
    if not row:
        abort(404)
    if key == "habits":
        Checkin.query.filter_by(habit_id=ident).delete()
    if key == "goals":
        GoalProgress.query.filter_by(goal_id=ident).delete()
    db.session.delete(row)
    db.session.commit()
    return jsonify(ok=True)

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
    return send_file(io.BytesIO(content), as_attachment=True, download_name="mylife-v02-backup.db")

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
                if version not in ((1,), (2,), (3,)) or source.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                    raise ValueError()
                # Preserve the current database before replacing its contents.
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                folder = Path(db.engine.url.database).parent / "backups"
                folder.mkdir(exist_ok=True)
                db.session.remove()
                db.engine.dispose()
                with closing(sqlite3.connect(db.engine.url.database)) as current, closing(sqlite3.connect(folder / (stamp + ".db"))) as saved:
                    current.backup(saved)
                    source.backup(current)
            db.session.remove()
            db.engine.dispose()
            migrate()
        except (sqlite3.Error, ValueError):
            return jsonify(error="This is not a valid version 0.2 backup."), 400
    return jsonify(ok=True)

@app.get("/export")
def export():
    data = {k: rows(k) for k in TABLES}
    data.update(export_planner())
    return send_file(io.BytesIO(json.dumps(data, indent=2).encode()),
                     as_attachment=True, download_name="mylife-v03.json", mimetype="application/json")

from planner import register_planner
export_planner = register_planner(app, db, TABLES)

with app.app_context():
    migrate()

if __name__ == "__main__":
    app.run(host=os.environ.get("MYLIFE_HOST", "127.0.0.1"), port=int(os.environ.get("MYLIFE_PORT", "5052")), debug=False)


