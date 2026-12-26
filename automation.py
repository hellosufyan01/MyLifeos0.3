"""Less typing: routine templates, quick entry, bulk actions, reports and suggestions."""
import json
from collections import Counter
from datetime import date, datetime, timedelta

from flask import abort, jsonify, render_template, request

from ownership import Owned, find, owned

BULK_LIMIT = 500
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def register_automation(app, db, tables, core):
    """``core`` holds the record helpers from app.py, so the same rules apply here."""

    class RoutineTemplate(Owned, db.Model):
        __tablename__ = "routine_templates"
        id = db.Column(db.Integer, primary_key=True)
        name = db.Column(db.String(80), nullable=False)
        # Clock times only; the date is chosen when the template is used.
        items = db.Column(db.Text, nullable=False)
        # Digits 0 (Monday) to 6: the days on which it is added by itself.
        weekdays = db.Column(db.String(7), nullable=False, default="")
        last_day = db.Column(db.String(10))

    routines = tables["routine"]

    # ---- routine templates ---------------------------------------------
    def on_day(day):
        return owned(routines).filter(routines.start.startswith(day, autoescape=True)).order_by(routines.start)

    def fill_day(template, day):
        """Add the activities that are not on that day already."""
        present = {(row.title, row.start) for row in on_day(day)}
        added = 0
        for item in json.loads(template.items):
            start = f"{day}T{item['start']}"
            if (item["title"], start) in present:
                continue
            values = dict(title=item["title"], category=item["category"], notes=item["notes"], start=start)
            if item["end"]:
                last = date.fromisoformat(day) + timedelta(days=item["end_offset"])
                values["end"] = f"{last.isoformat()}T{item['end']}"
            db.session.add(routines(**core["validate"]("routine", values)))
            added += 1
        return added

    def form_day():
        return date.fromisoformat(request.form.get("day") or date.today().isoformat()).isoformat()

    @app.post("/routine-templates")
    def save_routine_template():
        name = request.form.get("name", "").strip()
        try:
            day = form_day()
        except ValueError:
            return jsonify(error="Enter a valid date."), 400
        if not name or len(name) > 80:
            return jsonify(error="Enter a name of up to 80 characters."), 400
        if owned(RoutineTemplate).filter_by(name=name).first():
            return jsonify(error="You already have a template with that name."), 400
        items = []
        for row in on_day(day):
            start, end = datetime.fromisoformat(row.start), datetime.fromisoformat(row.end) if row.end else None
            items.append(dict(title=row.title, category=row.category or "", notes=row.notes or "",
                              start=start.strftime("%H:%M"), end=end.strftime("%H:%M") if end else "",
                              end_offset=(end.date() - start.date()).days if end else 0))
        if not items:
            return jsonify(error="There are no activities with a start time on that day."), 400
        db.session.add(RoutineTemplate(name=name, items=json.dumps(items), weekdays=""))
        db.session.commit()
        return jsonify(ok=True, message=f"Saved “{name}” with {len(items)} activities.")

    @app.post("/routine-templates/<int:ident>/<action>")
    def use_routine_template(ident, action):
        template = find(RoutineTemplate, ident)
        if not template or action not in ("apply", "weekdays", "delete"):
            abort(404)
        message = "Template deleted. Activities it added are kept."
        if action == "apply":
            try:
                day = form_day()
                added = fill_day(template, day)
            except (ValueError, OverflowError):
                db.session.rollback()
                return jsonify(error="Enter a valid date."), 400
            message = f"Added {added} activities." if added else "Those activities are already on that day."
        elif action == "weekdays":
            template.weekdays = "".join(d for d in "0123456" if d in request.form.getlist("weekdays"))
            message = "Saved. It is added by itself on the chosen days." if template.weekdays else "Automatic adding is off."
        else:
            db.session.delete(template)
        db.session.commit()
        return jsonify(ok=True, message=message)

    def add_due_routines():
        """Fill today from templates set for this weekday, once per day."""
        today = date.today()
        for template in owned(RoutineTemplate).filter(RoutineTemplate.weekdays.contains(str(today.weekday()))).all():
            # A single statement decides who does the work when several processes run.
            claimed = owned(RoutineTemplate).filter(
                RoutineTemplate.id == template.id,
                db.or_(RoutineTemplate.last_day.is_(None), RoutineTemplate.last_day != today.isoformat())
            ).update({"last_day": today.isoformat()}, synchronize_session=False)
            if claimed:
                fill_day(template, today.isoformat())

    table = RoutineTemplate.__table__
    app.extensions["due_work"].append((db.select(table.c.user_id).where(table.c.weekdays != ""), add_due_routines))

    def templates():
        return [dict(id=t.id, name=t.name, items=json.loads(t.items), weekdays=t.weekdays)
                for t in owned(RoutineTemplate).order_by(RoutineTemplate.name)]

    # ---- quick entry and bulk actions ----------------------------------
    @app.post("/quick/water")
    def quick_water():
        try:
            amount = int(request.form.get("ml", ""))
            if not 1 <= amount <= 10000:
                raise ValueError
        except ValueError:
            return jsonify(error="Enter 1–10000 ml."), 400
        app.extensions["log_water"](date.today().isoformat(), amount)
        db.session.commit()
        return jsonify(ok=True, message=f"Added {amount} ml of water.")

    def usual_expenses():
        """Expenses entered with the same details at least twice in 60 days."""
        since = (date.today() - timedelta(days=60)).isoformat()
        seen = Counter((r["title"], r["amount"], r["category"] or "", r["payment"] or "")
                       for r in core["rows"]("expenses") if since <= (r["day"] or "") and r["amount"])
        return [dict(zip(("title", "amount", "category", "payment"), key))
                for key, count in seen.most_common(4) if count > 1]

    @app.post("/bulk/<key>")
    def bulk(key):
        action = request.form.get("action")
        if key not in tables or action not in ("complete", "delete", "move"):
            abort(404)
        if (action == "complete" and key not in core["completable"]) or (action == "move" and key != "tasks"):
            abort(404)
        try:
            idents = sorted({int(value) for value in request.form.getlist("ids")})
            day = date.fromisoformat(request.form.get("day", "")).isoformat() if action == "move" else None
        except ValueError:
            return jsonify(error="Choose records, and a date to move them to."), 400
        if not 1 <= len(idents) <= BULK_LIMIT:
            return jsonify(error=f"Choose 1 to {BULK_LIMIT} records."), 400
        core["begin_write"]()
        chosen = [find(tables[key], ident, lock=True) for ident in idents]
        # All or nothing, so the result is never a surprise.
        if None in chosen:
            db.session.rollback()
            return jsonify(error="Some of these records no longer exist. Reload the page and try again."), 404
        for row in chosen:
            if action == "delete":
                core["remove"](key, row, commit=False)
            else:
                core["store"](key, row, {"completed": True} if action == "complete" else {"due": day}, commit=False)
        db.session.commit()
        done = {"complete": "marked done", "delete": "deleted", "move": f"moved to {day}"}[action]
        return jsonify(ok=True, message=f"{len(chosen)} {'record' if len(chosen) == 1 else 'records'} {done}.")

    # ---- reports and suggestions ---------------------------------------
    def within(items, start, end, field="day"):
        return [r for r in items if start <= (r.get(field) or "")[:10] <= end]

    def total(items, field):
        return sum(r[field] or 0 for r in items)

    def figures(first, last):
        rows, start, end = core["rows"], first.isoformat(), last.isoformat()
        days = (last - first).days + 1
        tasks, sleep = rows("tasks"), [core["sleep_minutes"](r) for r in within(rows("sleep"), start, end)]
        sleep = [minutes for minutes in sleep if minutes]
        activities = within(rows("routine"), start, end, "start")
        # A habit only counts from the day it was added or first checked.
        checks = [c for c in owned(core["checkin"]) if c.completed]
        first_seen = {h["id"]: min([h["created"][:10]] + [c.day for c in checks if c.habit_id == h["id"]])
                      for h in rows("habits")}
        possible = sum(max(0, (last - max(first, date.fromisoformat(seen))).days + 1) for seen in first_seen.values())
        return dict(days=days, tasks_done=len(within([t for t in tasks if t["completed"]], start, end, "completed_on")),
                    tasks_open=len(within([t for t in tasks if not t["completed"]], start, end, "due")),
                    checks=sum(start <= c.day <= end for c in checks), possible=possible,
                    spent=total(within(rows("expenses"), start, end), "amount"),
                    earned=total(within(rows("income"), start, end), "amount"),
                    study=total(within(rows("study"), start, end), "minutes"),
                    fitness=total(within(rows("fitness"), start, end), "minutes"),
                    sleep=round(sum(sleep) / len(sleep)) if sleep else 0,
                    water=round(sum(app.extensions["water_total"]((first + timedelta(days=n)).isoformat())
                                    for n in range(days)) / days),
                    routine_done=sum(bool(r["completed"]) for r in activities), routine=len(activities))

    def suggestions(today):
        """Plain rules over the person's own records. Nothing leaves the app."""
        rows, found = core["rows"], []
        open_tasks = [t for t in rows("tasks") if not t["completed"]]
        overdue = [t for t in open_tasks if t["due"] and t["due"] < today.isoformat()]
        if overdue:
            found.append((f"{len(overdue)} {'task is' if len(overdue) == 1 else 'tasks are'} overdue. "
                          "Finish them or move them to a new date.", "/page/tasks?status=overdue"))
        undated = [t for t in open_tasks if t["priority"] == "High" and not t["due"]]
        if undated:
            found.append((f"“{undated[0]['title']}” is high priority but has no deadline.", "/page/tasks"))
        month = today.strftime("%Y-%m")
        budget = sum(b["amount"] or 0 for b in rows("budgets") if b["title"] == month)
        spent = total([e for e in rows("expenses") if (e["day"] or "").startswith(month)], "amount")
        if budget:
            length = ((today.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)).day
            if spent > budget:
                found.append((f"This month's spending is ₹{spent - budget:,.0f} over the budget.", "/page/finances"))
            elif today.day >= 5 and spent / budget > today.day / length + .15:
                found.append((f"{spent / budget:.0%} of the budget is spent and {today.day / length:.0%} "
                              "of the month has passed.", "/page/finances"))
        elif spent:
            found.append(("Set a budget for this month to see how much is left.", "/page/finances"))
        week = (today - timedelta(days=7)).isoformat()
        yesterday = (today - timedelta(days=1)).isoformat()
        checks = Counter(c.habit_id for c in owned(core["checkin"]) if c.completed and week <= c.day <= yesterday)
        for habit in rows("habits"):
            if habit["created"][:10] <= week and checks[habit["id"]] <= 3:
                found.append((f"“{habit['name']}” was done on {checks[habit['id']]} of the last 7 days. "
                              "A reminder may help.", "/planner"))
                break
        return [dict(text=text, link=link) for text, link in found[:5]]

    def duration(minutes):
        return f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"

    @app.get("/reports")
    def reports():
        period = "weekly" if request.args.get("period") == "weekly" else "daily"
        try:
            last = min(date.fromisoformat(request.args.get("day") or date.today().isoformat()), date.today())
            length = 7 if period == "weekly" else 1
            first = last - timedelta(days=length - 1)
            before = figures(first - timedelta(days=length), first - timedelta(days=1))
        except (ValueError, OverflowError):
            abort(400, description="Enter a valid date.")
        now, step = figures(first, last), timedelta(days=length)

        def line(label, key, show, note=""):
            return dict(label=label, value=show(now[key]), before=show(before[key]), note=note)
        money = lambda value: f"₹{value:,.2f}"
        lines = [line("Tasks completed", "tasks_done", str, f"{now['tasks_open']} due and still open" if now["tasks_open"] else ""),
                 line("Habit check-ins", "checks", str, f"of {now['possible']} possible" if now["possible"] else ""),
                 line("Routine activities done", "routine_done", str, f"of {now['routine']} planned" if now["routine"] else ""),
                 line("Spent", "spent", money), line("Income", "earned", money),
                 line("Study", "study", duration), line("Fitness", "fitness", duration),
                 line("Sleep" if length == 1 else "Average sleep", "sleep", lambda m: duration(m) if m else "No entry"),
                 line("Water" if length == 1 else "Average water a day", "water", lambda ml: f"{ml:,} ml")]
        return render_template("reports.html", page="reports", period=period, first=first, last=last, lines=lines,
                               previous=(last - step).isoformat(),
                               following=(last + step).isoformat() if last + step <= date.today() else None,
                               suggestions=suggestions(date.today()) if last == date.today() else [])

    return dict(templates=templates, usual_expenses=usual_expenses, suggestions=suggestions)
