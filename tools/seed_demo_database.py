"""Create a fresh SQLite database populated with synthetic MyLifeOS demo data."""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
# A made-up account for made-up records. Never use it for real data.
DEMO_EMAIL = "demo@example.com"
DEMO_PASSWORD = "demo-password"


def seed(database: Path) -> None:
    """Build a new demo database and publish it without replacing an existing file."""
    database = database.expanduser().resolve()
    if database.suffix.lower() != ".db":
        raise ValueError("Choose a new SQLite filename ending in .db.")
    if not database.is_relative_to(ROOT.resolve()):
        raise ValueError("Choose a demo database path inside this MyLifeOS 0.3 repository.")
    if database == (ROOT / "mylife_v03.db").resolve():
        raise ValueError("The application's default database is not a demo target.")
    if database.exists():
        raise FileExistsError(f"Refusing to overwrite existing database: {database}")

    database.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".mylife-demo-", dir=database.parent) as staging:
        staged_database = Path(staging) / "demo.db"
        os.environ.pop("DATABASE_URL", None)
        os.environ["MYLIFE_DATABASE"] = str(staged_database)
        sys.path.insert(0, str(ROOT))
        import app as project  # Imported after setting a new, isolated database path.
        from ownership import acting_as

        today = date.today()
        def add(key: str, completed_on: str | None = None, **values):
            # Apply the same checks as the app's forms, so that demo records behave
            # like real ones and can be edited during a demonstration.
            row = project.TABLES[key](**project.validate(key, values))
            if completed_on:
                row.completed_on = completed_on
            project.db.session.add(row)
            project.db.session.flush()
            return row

        with project.app.app_context():
            user_id = project.app.extensions["auth"]["create_user"](DEMO_EMAIL, DEMO_PASSWORD)
        with project.app.app_context(), acting_as(user_id):
            habits = [
                add("habits", name="Morning reading", category="Learning", kind="Positive"),
                add("habits", name="Daily movement", category="Health", kind="Positive"),
                add("habits", name="Plan the day", category="Productivity", kind="Positive"),
            ]
            tasks = [
                add("tasks", title="Polish the mini-project demo", category="College", priority="High",
                    due=today.isoformat(), completed=False),
                add("tasks", title="Review weekly goals", category="Personal", priority="Normal",
                    due=(today + timedelta(days=2)).isoformat(), completed=False),
                add("tasks", title="Organize study notes", category="Study", priority="Low",
                    due=(today - timedelta(days=1)).isoformat(), completed=True,
                    completed_on=(today - timedelta(days=1)).isoformat()),
            ]

            extras = {6: ("Groceries", 640, "Food", "Cash"), 5: ("Mobile recharge", 299, "Bills", "UPI"),
                      4: ("Notebook and pens", 180, "Study", "Cash"), 2: ("Movie ticket", 250, "Leisure", "Card"),
                      1: ("Printing project report", 120, "College", "UPI")}
            meals = [("Poha and tea", "1 plate", 8, 200), ("Dal, rice and sabzi", "1 plate", 18, 300),
                     ("Roti and paneer", "3 rotis", 24, 300)]
            journal = {4: "Finished the database chapter today. Drawing the tables first made it much easier.",
                       2: "Practised the presentation once. It ran long, so I need to cut two slides.",
                       0: "Feeling ready. Today is for a last check and an early night."}
            for offset in range(6, -1, -1):
                day = today - timedelta(days=offset)
                for index, habit in enumerate(habits):
                    if (offset + index) % 4 != 0:
                        project.db.session.add(project.Checkin(
                            habit_id=habit.id, day=day.isoformat(), completed=True))
                spending = [("Bus and metro", 60, "Transport", "UPI"), ("Lunch at canteen", 90, "Food", "UPI")]
                if offset in extras:
                    spending.append(extras[offset])
                for title, amount, category, payment in spending:
                    add("expenses", title=title, amount=amount, category=category, payment=payment,
                        day=day.isoformat())
                if offset in (1, 5):
                    add("income", title="Tutoring", amount=1500, category="Part-time work",
                        day=day.isoformat())
                add("study", title="Computer Science", topic=("Algorithms" if offset % 2 else "Databases"),
                    minutes=35 + (offset % 3) * 10, completed=True, day=day.isoformat())
                if offset % 2 == 0:
                    add("fitness", title="Strength training", category="Workout", sets=3, reps=10,
                        minutes=35, day=day.isoformat())
                add("sleep", title="Night sleep",
                    bed=f"{(day - timedelta(days=1)).isoformat()}T{('23:00', '23:30', '22:45')[offset % 3]}",
                    wake=f"{day.isoformat()}T{('06:30', '07:00', '06:15')[offset % 3]}", day=day.isoformat())
                add("mood", title=("Good" if offset % 3 else "Great"), stress=2 + offset % 3,
                    energy=3 + offset % 2, day=day.isoformat())
                if offset in (0, 2, 4):
                    add("journal", title="Daily reflection", day=day.isoformat(),
                        notes=journal[offset])
                for title, quantity, protein, millilitres in meals:
                    add("nutrition", title=title, quantity=quantity, protein=protein, water=millilitres,
                        day=day.isoformat())
                weekend = day.weekday() >= 5
                for title, category, start, end in (
                    ("Morning walk", "Health", "06:30", "07:00"),
                    ("Breakfast and planning", "Morning", "08:00", "08:30"),
                    ("Household chores", "Home", "10:00", "11:00") if weekend else
                    ("Focused study", "Study", "17:00", "18:30"),
                    ("Evening review", "Evening", "20:30", "20:45"),
                ):
                    # Today's activities are still to do, so they can be completed live.
                    done = offset > 0 and not (title == "Evening review" and offset == 4)
                    add("routine", title=title, category=category, start=f"{day.isoformat()}T{start}",
                        end=f"{day.isoformat()}T{end}", completed=done)

            goal = add("goals", title="Complete the semester project", description="Build and present MyLifeOS.",
                       period="Long-term", start=(today - timedelta(days=14)).isoformat(),
                       target=(today + timedelta(days=30)).isoformat(), priority="High", progress=65,
                       status="Active", milestones="Core app, demo walkthrough, final report")
            for offset, progress in ((14, 10), (7, 35), (3, 50), (0, 65)):
                project.db.session.add(project.GoalProgress(
                    goal_id=goal.id, progress=progress,
                    recorded=datetime.combine(today - timedelta(days=offset), datetime.min.time())))
            add("budgets", title=today.strftime("%Y-%m"), amount=6000)
            project.db.session.add(project.UserPreference(key="name", value="Demo student"))

            water = project.db.metadata.tables["planner_water"]
            reminder = project.db.metadata.tables["planner_reminders"]
            series = project.db.metadata.tables["planner_repeat_tasks"]
            project.db.session.execute(project.db.metadata.tables["routine_templates"].insert().values(
                user_id=user_id, name="College day", weekdays="", items=json.dumps([
                    dict(title=title, category=category, notes="", start=start, end=end, end_offset=0)
                    for title, category, start, end in (
                        ("Morning walk", "Health", "06:30", "07:00"), ("Lectures", "College", "09:30", "13:00"),
                        ("Focused study", "Study", "17:00", "18:30"), ("Evening review", "Evening", "20:30", "20:45"))])))
            project.db.session.execute(water.insert().values(user_id=user_id, day=today.isoformat(), ml=1250))
            project.db.session.execute(reminder.insert().values(
                user_id=user_id,
                title="Start evening study", category="Study", zone="Asia/Kolkata", repeat="daily",
                interval=120, active_start="09:00", active_end="21:00", water_target=2000,
                next_at=datetime.combine(today + timedelta(days=1), datetime.min.time()).replace(hour=11, minute=15),
                clock_time="16:45:00", enabled=True))
            project.db.session.execute(series.insert().values(
                user_id=user_id,
                title="Stretch break", frequency="daily",
                next_day=(today + timedelta(days=1)).isoformat(), enabled=True))
            project.db.session.commit()
            project.db.session.remove()
            project.db.engine.dispose()

        try:
            os.link(staged_database, database)
        except FileExistsError:
            raise FileExistsError(f"Refusing to overwrite existing database: {database}")
        except OSError:
            # Exclusive creation is a safe fallback on filesystems without hard links.
            with staged_database.open("rb") as source, database.open("xb") as destination:
                shutil.copyfileobj(source, destination)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=Path,
                        help="new .db path for synthetic demo data; existing files are never replaced")
    args = parser.parse_args()
    try:
        seed(args.database)
    except (OSError, ValueError) as error:
        print(f"Demo database was not created: {error}", file=sys.stderr)
        return 2
    print(f"Created synthetic MyLifeOS demo database: {args.database.expanduser().resolve()}")
    print(f"Sign in as {DEMO_EMAIL} with the password {DEMO_PASSWORD}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
