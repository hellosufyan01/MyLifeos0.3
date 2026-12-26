"""Planning extensions. Records and scheduled work are kept separate for each account."""
from datetime import datetime, date, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from threading import Lock, Event, Thread
from flask import jsonify, render_template, request

from ownership import Owned, acting_as, current_user_id, find, owned

def register_planner(app, db, tables):
    tick_lock = Lock()
    class WaterLog(Owned, db.Model):
        __tablename__ = "planner_water"
        id = db.Column(db.Integer, primary_key=True)
        day = db.Column(db.String(10), nullable=False)
        ml = db.Column(db.Integer, nullable=False)
        created = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), nullable=False)

    class Reminder(Owned, db.Model):
        __tablename__ = "planner_reminders"
        id = db.Column(db.Integer, primary_key=True)
        title = db.Column(db.String(120), nullable=False)
        category = db.Column(db.String(40), nullable=False)
        zone = db.Column(db.String(80), nullable=False, default="UTC")
        repeat = db.Column(db.String(20), nullable=False)
        interval = db.Column(db.Integer, nullable=False, default=120)
        active_start = db.Column(db.String(5), nullable=False, default="09:00")
        active_end = db.Column(db.String(5), nullable=False, default="21:00")
        water_target = db.Column(db.Integer, nullable=False, default=2000)
        next_at = db.Column(db.DateTime, nullable=False)
        clock_time = db.Column(db.String(24))
        enabled = db.Column(db.Boolean, nullable=False, default=True)

    class Notice(Owned, db.Model):
        __tablename__ = "planner_notices"
        id = db.Column(db.Integer, primary_key=True)
        reminder_id = db.Column(db.Integer, db.ForeignKey("planner_reminders.id"), nullable=False)
        occurrence = db.Column(db.String(80), unique=True, nullable=False)
        title = db.Column(db.String(120), nullable=False)
        created = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), nullable=False)
        read = db.Column(db.Boolean, default=False, nullable=False)

    class RepeatTask(Owned, db.Model):
        __tablename__ = "planner_repeat_tasks"
        id = db.Column(db.Integer, primary_key=True)
        title = db.Column(db.String(120), nullable=False)
        frequency = db.Column(db.String(10), nullable=False)
        next_day = db.Column(db.String(10), nullable=False)
        enabled = db.Column(db.Boolean, default=True, nullable=False)

    class Occurrence(Owned, db.Model):
        __tablename__ = "planner_occurrences"
        id = db.Column(db.Integer, primary_key=True)
        series_id = db.Column(db.Integer, db.ForeignKey("planner_repeat_tasks.id"), nullable=False)
        day = db.Column(db.String(10), nullable=False)
        task_id = db.Column(db.Integer, db.ForeignKey("tasks.id"))
        __table_args__ = (db.UniqueConstraint("series_id", "day"),)

    class Subtask(Owned, db.Model):
        __tablename__ = "planner_subtasks"
        id = db.Column(db.Integer, primary_key=True)
        task_id = db.Column(db.Integer, db.ForeignKey("tasks.id"), nullable=False)
        title = db.Column(db.String(120), nullable=False)
        done = db.Column(db.Boolean, default=False, nullable=False)

    Operation = app.extensions["operation_model"]

    def previous_operation(operation):
        return owned(Operation).filter_by(id=operation).first() if operation else None

    def water_total(day):
        """Water logged here and water logged with meals, counted together."""
        meals = tables["nutrition"]
        return sum(db.session.query(db.func.coalesce(db.func.sum(amount), 0))
                   .filter(model.user_id == current_user_id(), model.day == day).scalar()
                   for model, amount in ((WaterLog, WaterLog.ml), (meals, meals.water)))

    app.extensions["water_total"] = water_total
    app.extensions["log_water"] = lambda day, ml: db.session.add(WaterLog(day=day, ml=ml))
    # Other modules add (query for user ids, function) to run with the planner.
    due_work = app.extensions.setdefault("due_work", [])

    from sqlalchemy import event
    @event.listens_for(tables["tasks"], "before_delete")
    def remove_task_links(mapper, connection, target):
        connection.execute(Subtask.__table__.delete().where(
            Subtask.task_id == target.id, Subtask.user_id == target.user_id))
        connection.execute(Occurrence.__table__.update().where(
            Occurrence.task_id == target.id, Occurrence.user_id == target.user_id).values(task_id=None))

    def utcnow():
        return datetime.now(timezone.utc).replace(tzinfo=None)

    def already_done(reminder, day, water):
        """Whether today's reason for this reminder is gone, so it can stay quiet."""
        if reminder.category == "Water":
            return water >= reminder.water_target
        if reminder.category == "Habit" and reminder.repeat != "once":
            habits = {row.id for row in owned(tables["habits"])}
            done = {row.habit_id for row in owned(app.extensions["checkin_model"]).filter_by(day=day, completed=True)}
            return bool(habits) and habits <= done
        return False

    def reminder_day(reminder):
        return datetime.now(ZoneInfo(reminder.zone)).date().isoformat()

    def advance(reminder, moment):
        zone = ZoneInfo(reminder.zone)
        local = moment.replace(tzinfo=timezone.utc).astimezone(zone)
        scheduled = reminder.next_at.replace(tzinfo=timezone.utc).astimezone(zone)
        start, end = time.fromisoformat(reminder.active_start), time.fromisoformat(reminder.active_end)
        if reminder.repeat == "once":
            reminder.enabled = False
            return
        if reminder.repeat == "daily":
            clock = time.fromisoformat(reminder.clock_time) if reminder.clock_time else scheduled.time().replace(tzinfo=None)
            nxt = datetime.combine(local.date(), clock, zone)
            if nxt.astimezone(timezone.utc).replace(tzinfo=None) <= moment:
                nxt = datetime.combine(local.date() + timedelta(days=1), clock, zone)
        else:
            step = timedelta(minutes=reminder.interval)
            if scheduled.date() == local.date() and start <= scheduled.time().replace(tzinfo=None) <= end:
                elapsed = moment - reminder.next_at
                nxt = (reminder.next_at + step * (elapsed // step + 1)).replace(tzinfo=timezone.utc).astimezone(zone)
            else:
                beginning = datetime.combine(local.date(), start, zone)
                elapsed = local - beginning
                nxt = beginning + step * (max(timedelta(0), elapsed) // step + 1)
        if reminder.repeat == "interval" and nxt.time().replace(tzinfo=None) > end:
            nxt = datetime.combine(nxt.date() + timedelta(days=1), start, zone)
        elif reminder.repeat == "interval" and nxt.time().replace(tzinfo=None) < start:
            nxt = datetime.combine(nxt.date(), start, zone)
        reminder.next_at = nxt.astimezone(timezone.utc).replace(tzinfo=None)

    def reminder_values(data):
        title = str(data.get("title", "")).strip()
        category = str(data.get("category", "Task"))
        zone = str(data.get("zone", "UTC"))
        tz = ZoneInfo(zone)
        repeat = data.get("repeat", "once")
        interval = int(data.get("interval", 120))
        target = int(data.get("water_target", 2000))
        start, end = data.get("active_start", "09:00"), data.get("active_end", "21:00")
        if not title or len(title) > 120 or repeat not in ("once", "daily", "interval"):
            raise ValueError("Enter a title and valid repeat setting.")
        if not 1 <= interval <= 1440 or not 1 <= target <= 10000:
            raise ValueError("Enter a valid interval and water target.")
        if time.fromisoformat(start) >= time.fromisoformat(end):
            raise ValueError("Active end must follow active start.")
        when = datetime.fromisoformat(data["when"])
        if when.tzinfo is not None:
            raise ValueError("Use a local date and time.")
        if not 2000 <= when.year <= 2999:
            raise ValueError("Enter a year from 2000 to 2999.")
        local = when.replace(tzinfo=tz)
        if local.astimezone(timezone.utc).astimezone(tz).replace(tzinfo=None) != when:
            raise ValueError("That local time does not exist because of a timezone change.")
        return dict(title=title, category=category[:40], zone=zone, repeat=repeat,
                    interval=interval, water_target=target, active_start=start, active_end=end,
                    clock_time=when.time().isoformat(),
                    next_at=local.astimezone(timezone.utc).replace(tzinfo=None))

    def tick():
        """Process the current user's due work."""
        with tick_lock:
            process_due()

    def tick_all():
        """Scheduler entry point: each account is processed on its own."""
        user_ids = set()
        with db.engine.connect() as connection:
            for model in (Reminder, RepeatTask):
                table = model.__table__
                query = db.select(table.c.user_id).where(
                    table.c.user_id.is_not(None), table.c.enabled.is_(True)).distinct()
                user_ids.update(connection.execute(query).scalars())
            for query, _ in due_work:
                user_ids.update(user_id for user_id in connection.execute(query).scalars() if user_id)
        for user_id in sorted(user_ids):
            db.session.remove()
            with acting_as(user_id):
                try:
                    tick()
                except Exception:
                    db.session.rollback()
                    app.logger.exception("Planner processing failed for one account")
        db.session.remove()

    def process_due():
        now = utcnow()
        for reminder in owned(Reminder).filter_by(enabled=True).all():
            if reminder.next_at > now:
                continue
            zone = ZoneInfo(reminder.zone)
            local = now.replace(tzinfo=timezone.utc).astimezone(zone)
            day = local.date().isoformat()
            start, end = time.fromisoformat(reminder.active_start), time.fromisoformat(reminder.active_end)
            if reminder.repeat == "interval" and not start <= local.time().replace(tzinfo=None) <= end:
                next_day = local.date() if local.time().replace(tzinfo=None) < start else local.date() + timedelta(days=1)
                reminder.next_at = datetime.combine(next_day, start, zone).astimezone(timezone.utc).replace(tzinfo=None)
                continue
            total = water_total(day)
            occurrence = f"{reminder.id}:{reminder.next_at.isoformat()}"
            if not already_done(reminder, day, total):
                if not owned(Notice).filter_by(occurrence=occurrence).first():
                    db.session.add(Notice(reminder_id=reminder.id, occurrence=occurrence, title=reminder.title))
            # Skip missed intervals instead of flooding the user after downtime.
            advance(reminder, now)
        for series in owned(RepeatTask).filter_by(enabled=True).all():
            # The same local calendar day as the rest of the app, not the UTC day.
            today = date.today()
            due = date.fromisoformat(series.next_day)
            steps = 0
            while due <= today and steps < 31:
                day = due.isoformat()
                if not owned(Occurrence).filter_by(series_id=series.id, day=day).first():
                    task = tables["tasks"](title=series.title, due=day, priority="Normal", completed=False)
                    db.session.add(task)
                    db.session.flush()
                    db.session.add(Occurrence(series_id=series.id, day=day, task_id=task.id))
                due += timedelta(days=1 if series.frequency == "daily" else 7)
                steps += 1
            series.next_day = due.isoformat()
        for _, work in due_work:
            work()
        db.session.commit()

    @app.get("/planner")
    def planner_home():
        return render_template("planner.html", page="planner", today=date.today().isoformat())

    @app.get("/calendar")
    def planning_calendar():
        return render_template("calendar.html", page="calendar")

    @app.get("/api/v1/planner")
    def planner_data():
        tick()
        try:
            today = date.fromisoformat(request.args.get("day", date.today().isoformat())).isoformat()
        except ValueError:
            return jsonify(error="Enter a valid date."), 400
        water = water_total(today)
        reminders = owned(Reminder).order_by(Reminder.next_at).all()
        done_today = {r.id: already_done(r, reminder_day(r), water_total(reminder_day(r))) for r in reminders}
        return jsonify(day=today, water_ml=water,
            water_history=[dict(id=w.id, day=w.day, ml=w.ml) for w in owned(WaterLog).order_by(WaterLog.id.desc()).limit(60)],
            reminders=[dict(id=r.id, title=r.title, category=r.category, zone=r.zone, repeat=r.repeat,
                interval=r.interval, active_start=r.active_start, active_end=r.active_end,
                water_target=r.water_target, next_at=r.next_at.isoformat()+"Z",
                local_when=r.next_at.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(r.zone)).strftime("%Y-%m-%dT%H:%M"), enabled=r.enabled,
                done_today=done_today[r.id])
                for r in reminders],
            notices=[dict(id=n.id, title=n.title, read=n.read, created=n.created.isoformat()+"Z")
                for n in owned(Notice).order_by(Notice.id.desc()).limit(100)],
            series=[dict(id=s.id, title=s.title, frequency=s.frequency, next_day=s.next_day, enabled=s.enabled)
                for s in owned(RepeatTask).order_by(RepeatTask.id.desc())])

    @app.post("/api/v1/planner/<kind>")
    def planner_create(kind):
        data = request.get_json(silent=True) or {}
        if not isinstance(data, dict):
            return jsonify(error="Enter valid planner values."), 400
        operation = data.get("operation_id")
        if operation is not None and (not isinstance(operation, str) or not 1 <= len(operation) <= 80):
            return jsonify(error="Invalid operation identifier."), 400
        previous = previous_operation(operation)
        if previous:
            if previous.action != "planner:" + kind:
                return jsonify(error="Operation conflict."), 409
            model = {"water":WaterLog, "reminders":Reminder, "series":RepeatTask, "subtasks":Subtask}.get(kind)
            row = find(model, previous.task_id) if model else None
            return jsonify(ok=True, id=previous.task_id, record=planner_record(row) if row else None)
        try:
            if kind == "water":
                amount = int(data.get("ml", 0))
                if not 1 <= amount <= 10000:
                    raise ValueError("Enter 1–10000 ml.")
                day = date.fromisoformat(data.get("day") or date.today().isoformat()).isoformat()
                db.session.add(WaterLog(day=day, ml=amount))
            elif kind == "reminders":
                db.session.add(Reminder(**reminder_values(data)))
            elif kind == "series":
                title = str(data.get("title", "")).strip()
                frequency = data.get("frequency")
                day = date.fromisoformat(data["day"]).isoformat()
                if not title or len(title) > 120 or frequency not in ("daily", "weekly"):
                    raise ValueError("Enter a title and frequency.")
                db.session.add(RepeatTask(title=title, frequency=frequency, next_day=day))
            elif kind == "subtasks":
                task_id = int(data["task_id"])
                title = str(data.get("title", "")).strip()
                if not find(tables["tasks"], task_id) or not title or len(title) > 120:
                    raise ValueError("Choose a task and enter a title.")
                db.session.add(Subtask(task_id=task_id, title=title))
            else:
                return jsonify(error="Unknown record type."), 404
            row = next(iter(db.session.new))
            db.session.flush()
            if operation:
                db.session.add(Operation(id=operation, action="planner:" + kind, task_id=row.id))
            db.session.commit()
            return jsonify(ok=True, id=row.id, record=planner_record(row))
        except (ValueError, TypeError, KeyError, ZoneInfoNotFoundError) as exc:
            db.session.rollback()
            return jsonify(error=str(exc)), 400

    @app.post("/api/v1/planner/<kind>/<int:ident>")
    def planner_update(kind, ident):
        model = {"reminders": Reminder, "notices": Notice, "series": RepeatTask,
                 "water": WaterLog, "subtasks": Subtask}.get(kind)
        data = request.get_json(silent=True) or {}
        if not isinstance(data, dict):
            return jsonify(error="Enter valid planner values."), 400
        operation = data.get("operation_id")
        if operation is not None and (not isinstance(operation, str) or not 1 <= len(operation) <= 80):
            return jsonify(error="Invalid operation identifier."), 400
        previous = previous_operation(operation)
        if previous:
            if previous.action != kind + ":update" or previous.task_id != ident:
                return jsonify(error="Operation conflict."), 409
            row = find(model, ident) if model else None
            return jsonify(ok=True, id=ident, record=planner_record(row) if row else None)
        row = find(model, ident) if model else None
        if not row:
            return jsonify(error="Record not found."), 404
        if "expected_enabled" in data and getattr(row, "enabled", None) != data["expected_enabled"]:
            return jsonify(error="Planner item changed on the server. Review the current version.",
                           current=dict(enabled=getattr(row, "enabled", None))), 409
        deleted = data.get("delete") is True
        if data.get("delete") is True:
            if kind == "series":
                return jsonify(error="Pause a series to retain its history."), 400
            if kind == "reminders":
                owned(Notice).filter_by(reminder_id=row.id).delete()
            db.session.delete(row)
        elif kind == "reminders" and data.get("edit") is True:
            try:
                values = reminder_values(data)
            except (ValueError, TypeError, KeyError, ZoneInfoNotFoundError) as exc:
                return jsonify(error=str(exc)), 400
            for key, value in values.items():
                setattr(row, key, value)
        elif kind in ("reminders", "series"):
            row.enabled = data["enabled"] if isinstance(data.get("enabled"), bool) else not row.enabled
        elif kind == "notices":
            row.read = True
        elif kind == "subtasks":
            row.done = not row.done
        else:
            return jsonify(error="Choose delete for this record."), 400
        if operation:
            db.session.add(Operation(id=operation, action=kind + ":update", task_id=ident))
        db.session.commit()
        return jsonify(ok=True, id=ident, record=planner_record(row) if not deleted else None)

    @app.get("/api/v1/tasks")
    def api_tasks():
        subtasks = {}
        for s in owned(Subtask).order_by(Subtask.id):
            subtasks.setdefault(s.task_id, []).append(dict(id=s.id, title=s.title, done=s.done))
        return jsonify([dict(id=t.id, title=t.title, completed=bool(t.completed), due=t.due,
            subtasks=subtasks.get(t.id, []))
            for t in owned(tables["tasks"]).order_by(tables["tasks"].id.desc())])

    @app.post("/api/v1/tasks")
    def api_create_task():
        data = request.get_json(silent=True) or {}
        if not isinstance(data, dict):
            return jsonify(error="Enter valid task values."), 400
        operation = data.get("operation_id")
        if operation is not None and (not isinstance(operation, str) or not 1 <= len(operation) <= 80):
            return jsonify(error="Invalid operation identifier."), 400
        previous = previous_operation(operation)
        if previous:
            return (jsonify(id=previous.task_id), 200) if previous.action == "create" else (jsonify(error="Operation conflict."), 409)
        title = str(data.get("title", "")).strip()
        priority = data.get("priority", "Normal")
        due = data.get("due") or None
        try:
            if due:
                due = date.fromisoformat(due).isoformat()
            if not title or len(title) > 250 or priority not in ("Low", "Normal", "High"):
                raise ValueError("Enter a title and valid priority.")
        except (ValueError, TypeError) as exc:
            return jsonify(error=str(exc)), 400
        task = tables["tasks"](title=title, priority=priority, due=due, completed=False)
        db.session.add(task)
        db.session.flush()
        if operation:
            db.session.add(Operation(id=operation, action="create", task_id=task.id))
        db.session.commit()
        return jsonify(id=task.id), 201

    @app.post("/api/v1/tasks/<int:ident>/complete")
    def api_complete(ident):
        data = request.get_json(silent=True) or {}
        if not isinstance(data, dict):
            return jsonify(error="Enter valid task values."), 400
        operation = data.get("operation_id")
        if operation is not None and (not isinstance(operation, str) or not 1 <= len(operation) <= 80):
            return jsonify(error="Invalid operation identifier."), 400
        previous = previous_operation(operation)
        if previous:
            return (jsonify(ok=True), 200) if previous.action == "complete" and previous.task_id == ident else (jsonify(error="Operation conflict."), 409)
        task = find(tables["tasks"], ident)
        if not task:
            return jsonify(error="Task not found."), 404
        expected = data.get("expected")
        if expected is not None and not isinstance(expected, dict):
            return jsonify(error="Invalid task snapshot."), 400
        if expected and not task.completed and (task.title != expected.get("title") or task.due != expected.get("due")):
            return jsonify(error="Task changed on the server. Review it before completing.",
                           current=dict(title=task.title, due=task.due)), 409
        if not task.completed:
            task.completed_on = date.today().isoformat()
        task.completed = True
        if operation:
            db.session.add(Operation(id=operation, action="complete", task_id=ident))
        db.session.commit()
        return jsonify(ok=True)

    @app.get("/api/v1/habits")
    def api_habits():
        return jsonify([dict(id=h.id, name=h.name, kind=h.kind) for h in owned(tables["habits"])])

    @app.cli.command("planner-tick")
    def planner_tick():
        """Process due local reminders and recurring tasks once."""
        tick_all()
        print("Planner processed.")

    def planner_record(row):
        return {column.name: (value.isoformat() if isinstance(value, (datetime, date)) else value)
                for column in row.__table__.columns if column.name != "user_id"
                for value in [getattr(row, column.name)]}

    app.extensions["planner_tick"] = tick_all

    def export_planner():
        result = {}
        for model in (WaterLog, Reminder, Notice, RepeatTask, Occurrence, Subtask, Operation):
            name = "planner_mobile_operations" if model is Operation else model.__tablename__
            result[name] = [planner_record(row) for row in owned(model).order_by(model.id)]
        return result

    return export_planner

def start_planner_worker(app, interval=30):
    stop = Event()
    def run():
        while not stop.is_set():
            with app.app_context():
                try:
                    app.extensions["planner_tick"]()
                except Exception:
                    app.extensions["sqlalchemy"].session.rollback()
                    app.logger.exception("Planner processing failed")
            stop.wait(interval)
    thread = Thread(target=run, name="mylife-planner", daemon=True)
    thread.start()
    return stop

