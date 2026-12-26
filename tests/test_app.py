import csv
import io
import json
import os
from pathlib import Path
import unittest
import sqlite3
from contextlib import closing
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta

import support
from support import TEMP, project

def setUpModule():
    global USER_ID, EMAIL
    USER_ID, EMAIL = support.create_user()

sqlite_only = unittest.skipUnless(support.USES_SQLITE, "exercises SQLite files directly")

# Signs a child process in to the made-up demo account.
DEMO_CLIENT = """import app, sys
sys.path.insert(0, 'tools')
from seed_demo_database import DEMO_EMAIL, DEMO_PASSWORD
c = app.app.test_client()
import re
page = c.get('/login').get_data(as_text=True)
c.post('/login', data=dict(email=DEMO_EMAIL, password=DEMO_PASSWORD,
                           _csrf=re.search('name="_csrf" value="([0-9a-f]+)"', page).group(1)))
c.environ_base['HTTP_X_CSRF_TOKEN'] = re.search('csrf-token" content="([0-9a-f]+)', c.get('/').get_data(as_text=True)).group(1)
"""

class ApplicationTests(unittest.TestCase):
    def setUp(self):
        self.client = support.login(EMAIL)
        # Only one budget is allowed per month, so tests must not share them.
        with self.as_user():
            project.TABLES["budgets"].query.delete()
            project.db.session.commit()

    def as_user(self):
        return support.as_user(USER_ID)

    def test_wsgi_entry_point(self):
        from wsgi import application
        self.assertIs(application, project.app)
        self.assertEqual(application.test_client().get("/health").status_code, 200)
        self.assertEqual(application.test_client().get("/").status_code, 302)

    def test_pages(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        for key, _, _ in project.NAV:
            path = "/" if key == "dashboard" else "/page/" + key
            self.assertEqual(self.client.get(path).status_code, 200, key)
        for period in ("daily", "weekly", "monthly", "yearly"):
            self.assertEqual(self.client.get("/page/analytics?period=" + period).status_code, 200)

    def test_crud(self):
        for key, (_, _, fields) in project.SPECS.items():
            payload = {}
            for name, spec in fields.items():
                if name in ("title", "name"):
                    payload[name] = spec["choices"][0] if spec["choices"] else "2031-07" if spec["kind"] == "month" else "Test record"
                elif spec["kind"] == "money":
                    payload[name] = "12.50"
            response = self.client.post("/record/" + key, data=payload)
            self.assertEqual(response.status_code, 200, (key, response.data))
            with self.as_user():
                ident = project.TABLES[key].query.order_by(project.TABLES[key].id.desc()).first().id
            self.assertEqual(self.client.post(f"/record/{key}/{ident}", data=payload).status_code, 200)
            self.assertEqual(self.client.post(f"/delete/{key}/{ident}").status_code, 200)

    def test_checkin_and_persistence(self):
        self.client.post("/record/habits", data={"name":"Read","kind":"Positive"})
        with self.as_user():
            ident = project.TABLES["habits"].query.order_by(project.TABLES["habits"].id.desc()).first().id
        self.assertEqual(self.client.post(f"/check/{ident}").status_code, 200)
        self.assertTrue(self.client.get(f"/history/{ident}").json[0]["completed"])
        with self.as_user():
            project.db.session.remove()
            project.db.engine.dispose()
            self.assertTrue(project.Checkin.query.filter_by(habit_id=ident).first().completed)

    def test_backup_restore(self):
        backup = self.client.get("/backup").data
        response = self.client.post("/restore", data={"backup":( __import__("io").BytesIO(backup), "backup.db")})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_validation(self):
        self.assertEqual(self.client.post("/record/tasks", data={"title":""}).status_code, 400)
        self.assertEqual(self.client.post("/record/expenses", data={"title":"Tea","amount":"NaN"}).status_code, 400)

    def test_planner_water_and_subtasks(self):
        self.assertEqual(self.client.get("/planner").status_code, 200)
        self.assertEqual(self.client.post("/api/v1/planner/water", json={"ml": 0}).status_code, 400)
        self.assertEqual(self.client.post("/api/v1/planner/water", json={"ml": 250}).status_code, 200)
        data = self.client.get("/api/v1/planner").json
        self.assertGreaterEqual(data["water_ml"], 250)
        task = self.client.post("/api/v1/tasks", json={"title": "Read"}).json["id"]
        self.assertEqual(self.client.post("/api/v1/planner/subtasks", json={"task_id": task, "title": "Chapter"}).status_code, 200)
        tasks = self.client.get("/api/v1/tasks").json
        self.assertEqual(next(t for t in tasks if t["id"] == task)["subtasks"][0]["title"], "Chapter")
        self.assertEqual(self.client.post(f"/api/v1/tasks/{task}/complete", json={}).status_code, 200)

    def test_planner_reminder_and_series(self):
        reminder = {"title": "Water", "category": "Water", "zone": "UTC", "repeat": "interval",
                    "when": "2000-01-01T10:00", "active_start": "00:00", "active_end": "23:59"}
        self.assertEqual(self.client.post("/api/v1/planner/reminders", json=reminder).status_code, 200)
        self.assertEqual(self.client.post("/api/v1/planner/series", json={"title": "Daily read", "frequency": "daily", "day": "2000-01-01"}).status_code, 200)
        first = self.client.get("/api/v1/planner").json
        second = self.client.get("/api/v1/planner").json
        self.assertEqual(len(first["notices"]), len(second["notices"]))
        self.assertTrue(any(t["title"] == "Daily read" for t in self.client.get("/api/v1/tasks").json))
        self.assertEqual(self.client.post("/api/v1/planner/reminders", json={**reminder, "zone": "Invalid/Zone"}).status_code, 400)

    def test_pwa_files(self):
        for path in ("/sw.js", "/static/manifest.webmanifest", "/static/offline.html", "/static/theme.js", "/static/app-icon-192.png", "/static/app-icon-512.png"):
            with self.client.get(path) as response:
                self.assertEqual(response.status_code, 200, path)
        self.assertEqual(self.client.get("/calendar").status_code, 200)

    def test_mobile_operation_retries_and_conflicts(self):
        payload = {"title": "Queued task", "operation_id": "create-test"}
        first = self.client.post("/api/v1/tasks", json=payload).json["id"]
        self.assertEqual(self.client.post("/api/v1/tasks", json=payload).json["id"], first)
        path = f"/api/v1/tasks/{first}/complete"
        self.assertEqual(self.client.post(path, json={"operation_id": "complete-test",
            "expected": {"title": "Old title", "due": None}}).status_code, 409)
        completion = {"operation_id": "complete-test", "expected": {"title": "Queued task", "due": None}}
        self.assertEqual(self.client.post(path, json=completion).status_code, 200)
        self.assertEqual(self.client.post(path, json=completion).status_code, 200)

    def test_dashboard_widgets(self):
        self.assertEqual(self.client.post("/dashboard-widgets", data={"widgets": ["highlights"]}).status_code, 200)
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("Daily highlights", page)
        self.assertNotIn("Habit check-in", page)
        self.assertEqual(self.client.post("/dashboard-widgets", data={"widgets": list(project.WIDGETS)}).status_code, 200)

    def test_legacy_expense_without_amount(self):
        with self.as_user():
            project.db.session.add(project.TABLES["expenses"](title="Legacy expense", amount=None))
            project.db.session.commit()
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("No amount", response.get_data(as_text=True))
        self.assertEqual(self.client.post("/record/expenses", data={"title":"Missing amount"}).status_code, 400)

    def test_export_history_and_preferences(self):
        self.client.post("/record/habits", data={"name":"Export habit"})
        with self.as_user():
            ident = project.TABLES["habits"].query.order_by(project.TABLES["habits"].id.desc()).first().id
        self.client.post(f"/check/{ident}")
        self.client.post("/record/goals", data={"title":"Export goal", "progress":"25"})
        self.client.post("/preferences", data={"name":"Export name"})
        data = self.client.get("/export").json
        self.assertTrue(any(c["habit_id"] == ident for c in data["checkins"]))
        self.assertTrue(data["goal_progress"])
        self.assertTrue(any(p["key"] == "name" for p in data["preferences"]))
        self.assertIn("schema_version", data)

    def test_finance_csv_export_includes_records_and_escapes_formulas(self):
        page = self.client.get("/page/finances")
        self.assertIn(b"/export/finances.csv", page.data)
        self.client.post("/record/expenses", data={"title":"=HYPERLINK(\"https://example.test\")",
            "amount":"12.50", "category":"Food", "payment":"Cash", "day":"2026-12-23",
            "notes":"@SUM(A1:A2)"})
        self.client.post("/record/income", data={"title":"Salary", "amount":"500.00",
            "category":"Work", "day":"2026-12-23"})
        self.client.post("/record/budgets", data={"title":"2026-12", "amount":"250.00"})

        response = self.client.get("/export/finances.csv")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.mimetype.startswith("text/csv"))
        self.assertIn("attachment", response.headers["Content-Disposition"])
        content = response.get_data(as_text=True).lstrip("\ufeff")
        rows = list(csv.DictReader(io.StringIO(content)))
        expense = next(row for row in rows if row["title"] == "'=HYPERLINK(\"https://example.test\")")
        self.assertIn("Income", [row["record_type"] for row in rows])
        self.assertIn("Budget", [row["record_type"] for row in rows])
        self.assertEqual(expense["record_type"], "Expense")
        self.assertEqual(expense["amount"], "12.50")
        self.assertEqual(expense["notes"], "'@SUM(A1:A2)")

    def test_finance_csv_date_range_filters_transactions_and_budgets(self):
        today = date(2099, 5, 15)
        older = date(2099, 4, 30)
        current_month = today.strftime("%Y-%m")
        old_month = older.strftime("%Y-%m")
        self.client.post("/record/expenses", data={"title":"Older expense", "amount":"9.00",
            "category":"Food", "day":older.isoformat()})
        self.client.post("/record/expenses", data={"title":"Current expense", "amount":"4.00",
            "category":"Food", "day":today.isoformat()})
        self.client.post("/record/income", data={"title":"Current income", "amount":"50.00",
            "category":"Work", "day":today.isoformat()})
        self.client.post("/record/budgets", data={"title":old_month, "amount":"100.00"})
        self.client.post("/record/budgets", data={"title":current_month, "amount":"200.00"})

        response = self.client.get(f"/export/finances.csv?start={today.isoformat()}&end={today.isoformat()}")
        rows = list(csv.DictReader(io.StringIO(response.get_data(as_text=True).lstrip("\ufeff"))))
        self.assertEqual([row["title"] for row in rows], ["Current expense", "Current income", current_month])
        self.assertEqual(self.client.get("/export/finances.csv?start=bad-date").status_code, 400)
        self.assertEqual(self.client.get("/export/finances.csv?start=2026-12-24&end=2026-12-23").status_code, 400)

    def test_demo_seed_creates_synthetic_database_and_refuses_overwrite(self):
        root = Path(__file__).resolve().parents[1]
        script = root / "tools" / "seed_demo_database.py"
        with tempfile.TemporaryDirectory(dir=root) as temp:
            database = Path(temp) / "demo.db"
            command = [sys.executable, str(script), "--database", str(database)]
            created = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=30)
            self.assertEqual(created.returncode, 0, created.stderr)
            self.assertTrue(database.is_file())
            with closing(sqlite3.connect(database)) as connection:
                for table in ("habits", "tasks", "expenses", "income", "budgets", "goals",
                              "fitness", "nutrition", "study", "sleep", "mood", "journal", "routine",
                              "checkin", "goal_progress", "planner_water", "planner_reminders",
                              "planner_repeat_tasks"):
                    self.assertGreater(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0,
                                       table)
            demo_env = dict(os.environ, MYLIFE_DATABASE=str(database))
            demo_env.pop("DATABASE_URL", None)
            route_check = subprocess.run([sys.executable, "-c",
                DEMO_CLIENT + "paths=['/','/page/finances','/page/analytics',"
                "'/page/sleep','/page/tasks','/planner','/calendar']; "
                "codes=[c.get(p).status_code for p in paths]; print(codes); assert all(x==200 for x in codes)"],
                cwd=root, env=demo_env, capture_output=True, text=True, timeout=30)
            self.assertEqual(route_check.returncode, 0, route_check.stderr + route_check.stdout)
            before = database.read_bytes()
            refused = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=30)
            self.assertEqual(refused.returncode, 2)
            self.assertEqual(database.read_bytes(), before)
        with tempfile.TemporaryDirectory() as outside:
            outside_database = Path(outside) / "demo.db"
            rejected = subprocess.run([sys.executable, str(script), "--database", str(outside_database)],
                                      cwd=root, capture_output=True, text=True, timeout=30)
            self.assertEqual(rejected.returncode, 2)
            self.assertFalse(outside_database.exists())

    def test_demo_seed_records_are_valid_and_routines_have_durations(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(dir=root) as temp:
            database = Path(temp) / "demo.db"
            created = subprocess.run([sys.executable, str(root / "tools" / "seed_demo_database.py"),
                                      "--database", str(database)],
                                     cwd=root, capture_output=True, text=True, timeout=30)
            self.assertEqual(created.returncode, 0, created.stderr)
            with closing(sqlite3.connect(database)) as connection:
                connection.row_factory = sqlite3.Row
                records = {key: [dict(row) for row in connection.execute(f'SELECT * FROM "{key}"')]
                           for key in project.SPECS}
        # Every seeded record must be one the application itself would accept.
        for key, items in records.items():
            for item in items:
                with self.subTest(module=key, record=item["id"]):
                    project.validate(key, item)
        by_day = {}
        for item in records["routine"]:
            start, end = datetime.fromisoformat(item["start"]), datetime.fromisoformat(item["end"])
            self.assertEqual(start.date(), end.date())
            minutes = (end - start).total_seconds() / 60
            self.assertTrue(10 <= minutes <= 120, item)
            by_day.setdefault(start.date(), []).append((start, end))
        self.assertEqual(len(by_day), 7)
        for slots in by_day.values():
            slots.sort()
            for (_, previous_end), (following_start, _) in zip(slots, slots[1:]):
                self.assertLessEqual(previous_end, following_start)

    def test_demo_routine_summary_shows_minutes_and_record_can_be_saved_again(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(dir=root) as temp:
            database = Path(temp) / "demo.db"
            subprocess.run([sys.executable, str(root / "tools" / "seed_demo_database.py"),
                            "--database", str(database)],
                           cwd=root, capture_output=True, text=True, timeout=30, check=True)
            demo_env = dict(os.environ, MYLIFE_DATABASE=str(database))
            demo_env.pop("DATABASE_URL", None)
            check = subprocess.run([sys.executable, "-c",
                DEMO_CLIENT +
                "assert c.get('/page/routine').status_code == 200\n"
                "from ownership import acting_as\n"
                "with app.app.test_request_context(), acting_as(1): summary = app.module_summary('routine')\n"
                "assert summary[1][1] > 0, summary\n"
                "r = c.get('/api/v1/records/routine').json[0]\n"
                "saved = c.post(f\"/record/routine/{r['id']}\", data={k: r[k] or '' for k in app.SPECS['routine'][2]})\n"
                "assert saved.status_code == 200, saved.get_data(as_text=True)"],
                cwd=root, env=demo_env, capture_output=True, text=True, timeout=30)
            self.assertEqual(check.returncode, 0, check.stderr)

    def test_dashboard_priorities_put_urgent_work_first(self):
        with self.as_user():
            project.TABLES["tasks"].query.delete()
            project.db.session.commit()
        for title, priority, due in (("later", "High", "2099-02-01"), ("undated", "High", ""),
                                     ("soon", "High", "2099-01-01"), ("low", "Low", "2098-01-01"),
                                     ("normal", "Normal", "2098-01-01")):
            self.client.post("/record/tasks", data={"title":title, "priority":priority, "due":due})
        with project.app.test_request_context(), support.acting_as(USER_ID):
            titles = [task["title"] for task in project.overview()["priorities"]]
        self.assertEqual(titles, ["soon", "later", "undated", "normal", "low"])

    def test_recurring_task_uses_the_local_day(self):
        planner = sys.modules["planner"]
        class LocalDate(date):
            @classmethod
            def today(cls):
                return cls(2031, 5, 2)
        class LateEveningUtc(datetime):
            @classmethod
            def now(cls, tz=None):
                # 00:30 on 2 May in India is still 1 May in UTC.
                return cls(2031, 5, 1, 19, 0, tzinfo=tz)
        real_date, real_datetime = planner.date, planner.datetime
        planner.date, planner.datetime = LocalDate, LateEveningUtc
        try:
            self.client.post("/api/v1/planner/series",
                             json={"title":"Local midnight", "frequency":"daily", "day":"2031-05-02"})
            self.client.get("/api/v1/planner")
        finally:
            planner.date, planner.datetime = real_date, real_datetime
        due = [task["due"] for task in self.client.get("/api/v1/tasks").json if task["title"] == "Local midnight"]
        self.assertEqual(due, ["2031-05-02"])
        for series in self.client.get("/api/v1/planner").json["series"]:
            if series["title"] == "Local midnight":
                self.client.post(f"/api/v1/planner/series/{series['id']}", json={"enabled":False})

    def test_impossible_values_are_refused_with_a_reason(self):
        self.assertEqual(self.client.post("/record/budgets", data={"title":"2031-01", "amount":"5"}).status_code, 200)
        cases = [("budgets", {"title":"banana", "amount":"5"}), ("budgets", {"title":"2031-13", "amount":"5"}),
                 ("budgets", {"title":"2031-01", "amount":"9"}),
                 ("goals", {"title":"x", "start":"2031-02-01", "target":"2031-01-01"}),
                 ("study", {"title":"x", "minutes":"1441"}), ("fitness", {"title":"x", "sets":"9" * 20}),
                 ("sleep", {"title":"x", "bed":"2031-01-01T00:00", "wake":"2031-01-03T00:00"}),
                 ("sleep", {"title":"x", "bed":"2031-01-01T00:00+05:30", "wake":"2031-01-01T08:00"}),
                 ("routine", {"title":"x", "start":"20310101", "end":"2031-01-01T08:00"})]
        for number, (key, values) in enumerate(cases):
            with self.subTest(module=key, values=values):
                form = self.client.post("/record/" + key, data=values)
                self.assertEqual(form.status_code, 400)
                self.assertTrue(form.json["error"])
                api = self.client.post("/api/v1/records/" + key,
                                       json={"operation_id":f"refused-{number}", "values":values})
                self.assertEqual(api.status_code, 400)
        budget = self.client.get("/api/v1/records/budgets").json[0]
        edited = self.client.post(f"/record/budgets/{budget['id']}", data={"title":"2031-01", "amount":"7"})
        self.assertEqual(edited.status_code, 200)

    def test_bad_requests_get_a_json_error(self):
        huge = "9" * 30
        reminder = {"title":"x", "when":"0001-01-01T00:00", "repeat":"once", "zone":"Asia/Kolkata"}
        for path, body in (("/api/v1/tasks", [1]), ("/api/v1/tasks/1/complete", [1]),
                           ("/api/v1/planner/reminders", reminder), (f"/api/v1/tasks/{huge}/complete", {}),
                           ("/api/v1/checkins", {"operation_id":"huge", "habit_id":int(huge),
                                                 "day":"2031-01-01", "completed":True})):
            with self.subTest(path=path):
                response = self.client.post(path, json=body)
                self.assertEqual(response.status_code, 400)
                self.assertTrue(response.json["error"])
        self.assertTrue(self.client.get("/api/v1/missing").json["error"])
        self.assertTrue(self.client.post("/delete/tasks/999999").json["error"])
        self.assertIn(b"<html", self.client.get("/page/missing").data)

    def test_task_title_limit_is_the_same_in_form_and_api(self):
        for length, status in ((250, True), (251, False)):
            title = "t" * length
            self.assertEqual(self.client.post("/record/tasks", data={"title":title}).status_code == 200, status)
            self.assertEqual(self.client.post("/api/v1/tasks", json={"title":title}).status_code == 201, status)

    def test_records_can_be_ticked_off_and_undone(self):
        for key, field in (("tasks", {"title":"Tick"}), ("study", {"title":"Tick"}), ("routine", {"title":"Tick"})):
            with self.subTest(module=key):
                self.client.post("/record/" + key, data=field)
                record = self.client.get("/api/v1/records/" + key).json[0]
                path = f"/complete/{key}/{record['id']}"
                self.assertEqual(self.client.post(path, data={"_expected":json.dumps(record)}).status_code, 200)
                changed = self.client.get("/api/v1/records/" + key).json[0]
                self.assertTrue(changed["completed"])
                self.assertEqual(self.client.post(path, data={"_expected":json.dumps(record)}).status_code, 409)
                self.assertEqual(self.client.post(path).status_code, 200)
                self.assertFalse(self.client.get("/api/v1/records/" + key).json[0]["completed"])
        self.assertEqual(self.client.post("/complete/expenses/1").status_code, 404)

    def test_records_are_shown_in_readable_form(self):
        self.client.post("/record/sleep", data={"title":"Readable", "bed":"2031-03-01T23:00",
                                                "wake":"2031-03-02T06:30", "day":"2031-03-02"})
        page = self.client.get("/page/sleep?day=2031-03-02").get_data(as_text=True)
        self.assertIn("01 Mar 2031, 23:00", page)
        self.assertIn("7 h 30 min", page)
        self.client.post("/record/expenses", data={"title":"Readable", "amount":"1234.5", "day":"2031-03-02"})
        self.assertIn("₹1,234.50", self.client.get("/page/finances").get_data(as_text=True))
        for section in ("goals", "nutrition", "mood"):
            self.assertIn('class="metrics"', self.client.get("/page/" + section).get_data(as_text=True))

    def test_daily_progress_excludes_future_tasks(self):
        from datetime import date, timedelta
        with self.as_user():
            before = project.overview()["daily_tasks"]
        self.client.post("/api/v1/tasks", json={"title":"Future only",
            "due":(date.today()+timedelta(days=7)).isoformat()})
        with self.as_user():
            self.assertEqual(project.overview()["daily_tasks"], before)

    def test_reminder_keeps_local_time_and_can_be_edited(self):
        from datetime import datetime, timezone, timedelta
        scheduled = (datetime.now(timezone.utc).replace(tzinfo=None, second=0, microsecond=0)
                     - timedelta(hours=1))
        payload = {"title":"Timed reminder", "zone":"UTC", "repeat":"daily", "when":scheduled.isoformat()}
        self.assertEqual(self.client.post("/api/v1/planner/reminders", json=payload).status_code, 200)
        data = self.client.get("/api/v1/planner").json
        reminder = next(r for r in data["reminders"] if r["title"] == "Timed reminder")
        self.assertEqual(reminder["local_when"], (scheduled+timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"))
        edited = self.client.post(f"/api/v1/planner/reminders/{reminder['id']}",
            json={**payload, "title":"Edited reminder", "edit":True})
        self.assertEqual(edited.status_code, 200)

    def test_record_api_conflict_and_retry(self):
        create = {"values":{"title":"Mobile expense","amount":"12.50"}, "operation_id":"expense-create"}
        ident = self.client.post("/api/v1/records/expenses", json=create).json["id"]
        self.assertEqual(self.client.post("/api/v1/records/expenses", json=create).json["id"], ident)
        rows = self.client.get("/api/v1/records/expenses").json
        original = next(r for r in rows if r["id"] == ident)
        update = {"values":{"title":"Edited expense","amount":"15.00"}, "expected":original,
                  "operation_id":"expense-update"}
        path = f"/api/v1/records/expenses/{ident}"
        self.assertEqual(self.client.post(path, json=update).status_code, 200)
        self.assertEqual(self.client.post(path, json=update).status_code, 200)
        self.assertEqual(self.client.post(path, json={**update,"operation_id":"stale-update"}).status_code, 409)
        current = next(r for r in self.client.get("/api/v1/records/expenses").json if r["id"] == ident)
        self.assertEqual(self.client.post(path, json={"delete":True,"expected":current,
            "operation_id":"expense-delete"}).status_code, 200)
        self.assertFalse(any(r["id"] == ident for r in self.client.get("/api/v1/records/expenses").json))

    def test_task_api_query_count(self):
        from sqlalchemy import event
        with project.app.app_context():
            engine = project.db.engine
        count = [0]
        def count_query(*args):
            count[0] += 1
        event.listen(engine, "before_cursor_execute", count_query)
        try:
            self.assertEqual(self.client.get("/api/v1/tasks").status_code, 200)
            self.assertLessEqual(count[0], 3)
            count[0] = 0
            self.assertEqual(self.client.get("/page/analytics?period=yearly").status_code, 200)
            self.assertLessEqual(count[0], 12)
        finally:
            event.remove(engine, "before_cursor_execute", count_query)

    def test_mobile_records_all_types(self):
        for key, (_, _, fields) in project.SPECS.items():
            values = {}
            for name, spec in fields.items():
                if name in ("title", "name"):
                    values[name] = spec["choices"][0] if spec["choices"] else "2031-07" if spec["kind"] == "month" else "Mobile sample"
                elif spec["kind"] == "money":
                    values[name] = "10.50"
            created = self.client.post("/api/v1/records/"+key,
                json={"values":values,"operation_id":"create-"+key})
            self.assertEqual(created.status_code, 200, (key, created.get_data(as_text=True)))
            ident = created.json["id"]
            record = created.json["record"]
            removed = self.client.post(f"/api/v1/records/{key}/{ident}",
                json={"delete":True,"expected":record,"operation_id":"delete-"+key})
            self.assertEqual(removed.status_code, 200, key)

    def test_mobile_checkin_settings_and_planner_retries(self):
        self.client.post("/record/habits", data={"name":"Mobile habit"})
        with self.as_user():
            habit = project.TABLES["habits"].query.order_by(project.TABLES["habits"].id.desc()).first().id
        check = {"habit_id":habit,"day":"2026-01-01","expected":None,
                 "completed":True,"operation_id":"mobile-checkin"}
        first = self.client.post("/api/v1/checkins", json=check)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(self.client.post("/api/v1/checkins", json=check).json["id"], first.json["id"])
        self.assertEqual(self.client.post("/api/v1/checkins", json={**check,"operation_id":"stale-checkin"}).status_code, 409)
        snapshot = self.client.get("/api/v1/settings").json
        snapshot.pop("widget_options")
        settings = {"expected":snapshot,"values":{"name":"Mobile name","widgets":["progress"]},
                    "operation_id":"mobile-settings"}
        self.assertEqual(self.client.post("/api/v1/settings", json=settings).status_code, 200)
        self.assertEqual(self.client.post("/api/v1/settings", json=settings).status_code, 200)
        self.assertEqual(self.client.post("/api/v1/settings",
            json={**settings,"operation_id":"stale-settings"}).status_code, 409)
        water = {"ml":250,"day":"2026-01-01","operation_id":"mobile-water"}
        first = self.client.post("/api/v1/planner/water", json=water)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(self.client.post("/api/v1/planner/water", json=water).json["id"], first.json["id"])

    def test_revision_tracks_changes_from_another_client(self):
        other = support.login(EMAIL)
        before = self.client.get("/api/v1/revision").json["version"]
        other.post("/api/v1/tasks", json={"title":"Other device"})
        after = self.client.get("/api/v1/revision").json["version"]
        self.assertGreater(after, before)
        self.client.get("/")
        self.assertEqual(self.client.get("/api/v1/revision").json["version"], after)

    def test_invalid_restore_preserves_current_records(self):
        import io
        path = Path(TEMP.name) / "incomplete.db"
        with closing(sqlite3.connect(path)) as connection:
            connection.execute("CREATE TABLE schema_version (id INTEGER PRIMARY KEY, version INTEGER NOT NULL)")
            connection.execute("INSERT INTO schema_version VALUES (1, 3)")
            connection.commit()
        self.client.post("/api/v1/tasks", json={"title":"Keep this task"})
        result = self.client.post("/restore", data={"backup":(io.BytesIO(path.read_bytes()),"incomplete.db")})
        self.assertEqual(result.status_code, 400)
        self.assertTrue(any(t["title"] == "Keep this task" for t in self.client.get("/api/v1/tasks").json))

    @sqlite_only
    def test_version_three_upgrade_preserves_records(self):
        path = Path(TEMP.name) / "version-three.db"
        with self.as_user():
            with closing(sqlite3.connect(project.db.engine.url.database)) as source, closing(sqlite3.connect(path)) as copy:
                source.backup(copy)
                copy.execute("DROP TABLE change_version")
                copy.execute("UPDATE schema_version SET version=3 WHERE id=1")
                copy.execute("INSERT INTO tasks (title, created, completed) VALUES ('Migration task', '2026-01-01 00:00:00', 0)")
                copy.commit()
        env = dict(os.environ, MYLIFE_DATABASE=str(path))
        env.pop("DATABASE_URL", None)
        subprocess.run([sys.executable, "-B", "-c", "import app"], cwd=Path(project.__file__).parent, env=env, check=True)
        with closing(sqlite3.connect(path)) as connection:
            self.assertEqual(connection.execute("SELECT version FROM schema_version WHERE id=1").fetchone()[0], 7)
            self.assertEqual(connection.execute("SELECT title FROM tasks WHERE title='Migration task'").fetchone()[0], "Migration task")
            self.assertIsNotNone(connection.execute("SELECT version FROM change_version WHERE id=1").fetchone())

    def test_goal_chart_uses_progress_history(self):
        import json, re
        self.client.post("/record/goals", data={"title":"Chart goal","progress":"20"})
        with self.as_user():
            goal = project.TABLES["goals"].query.order_by(project.TABLES["goals"].id.desc()).first()
            ident = goal.id
        self.client.post(f"/record/goals/{ident}", data={"title":"Chart goal","progress":"45"})
        page = self.client.get("/page/analytics?period=daily").get_data(as_text=True)
        buckets = json.loads(re.search(r'<script type="application/json" id="buckets">(.*?)</script>', page).group(1))
        with self.as_user():
            latest = {}
            for row in project.GoalProgress.query.order_by(project.GoalProgress.recorded, project.GoalProgress.id):
                latest[row.goal_id] = row.progress
        self.assertEqual(buckets[0]["goals"], sum(latest.values()))

    def test_planner_update_retry(self):
        payload = {"title":"Retry reminder","zone":"UTC","repeat":"daily","when":"2099-01-01T10:00",
                   "operation_id":"retry-reminder-create"}
        ident = self.client.post("/api/v1/planner/reminders", json=payload).json["id"]
        path = f"/api/v1/planner/reminders/{ident}"
        update = {"enabled":False,"expected_enabled":True,"operation_id":"retry-reminder-update"}
        self.assertEqual(self.client.post(path, json=update).status_code, 200)
        self.assertEqual(self.client.post(path, json=update).status_code, 200)
        self.assertEqual(self.client.post(path, json={**update,"operation_id":"stale-reminder-update"}).status_code, 409)

    @sqlite_only
    def test_reminder_clock_migration_and_dst_validation(self):
        self.assertEqual(self.client.post("/api/v1/planner/reminders", json={"title":"Clock migration",
            "zone":"America/New_York","repeat":"daily","when":"2027-02-01T02:30"}).status_code, 200)
        self.assertEqual(self.client.post("/api/v1/planner/reminders", json={"title":"Missing time",
            "zone":"America/New_York","repeat":"daily","when":"2027-03-14T02:30"}).status_code, 400)
        path = Path(TEMP.name) / "version-four.db"
        with self.as_user():
            with closing(sqlite3.connect(project.db.engine.url.database)) as source, closing(sqlite3.connect(path)) as copy:
                source.backup(copy)
                copy.execute("ALTER TABLE planner_reminders DROP COLUMN clock_time")
                copy.execute("UPDATE schema_version SET version=4 WHERE id=1")
                copy.commit()
        env = dict(os.environ, MYLIFE_DATABASE=str(path))
        env.pop("DATABASE_URL", None)
        subprocess.run([sys.executable, "-B", "-c", "import app"], cwd=Path(project.__file__).parent, env=env, check=True)
        with closing(sqlite3.connect(path)) as connection:
            self.assertEqual(connection.execute("SELECT clock_time FROM planner_reminders WHERE title='Clock migration'").fetchone()[0], "02:30:00")
        self.assertTrue(list((path.parent / "backups").glob("pre-migration-*.db")))

    def test_web_edit_rejects_stale_record(self):
        import json
        ident = self.client.post("/api/v1/records/tasks",
            json={"values":{"title":"Original"},"operation_id":"web-original"}).json["id"]
        original = next(r for r in self.client.get("/api/v1/records/tasks").json if r["id"] == ident)
        self.client.post(f"/record/tasks/{ident}", data={"title":"Other device"})
        response = self.client.post(f"/record/tasks/{ident}",
            data={"title":"Stale edit","_expected":json.dumps(original)})
        self.assertEqual(response.status_code, 409)
        current = next(r for r in self.client.get("/api/v1/records/tasks").json if r["id"] == ident)
        self.assertEqual(current["title"], "Other device")

    def test_unchanged_goal_does_not_add_history(self):
        self.client.post("/record/goals", data={"title":"History test","progress":"30"})
        with self.as_user():
            goal = project.TABLES["goals"].query.order_by(project.TABLES["goals"].id.desc()).first()
            ident = goal.id
            before = project.GoalProgress.query.filter_by(goal_id=ident).count()
        self.client.post(f"/record/goals/{ident}", data={"title":"Renamed","progress":"30"})
        with self.as_user():
            self.assertEqual(project.GoalProgress.query.filter_by(goal_id=ident).count(), before)

    @sqlite_only
    def test_migration_preserves_tasks(self):
        path = Path(TEMP.name) / "old-schema.db"
        with closing(sqlite3.connect(path)) as connection:
            connection.execute("CREATE TABLE schema_version (id INTEGER PRIMARY KEY, version INTEGER NOT NULL)")
            connection.execute("INSERT INTO schema_version VALUES (1, 2)")
            connection.execute("CREATE TABLE tasks (id INTEGER PRIMARY KEY, title TEXT)")
            connection.execute("INSERT INTO tasks VALUES (1, 'Existing task')")
            connection.commit()
        env = dict(os.environ, MYLIFE_DATABASE=str(path))
        subprocess.run([sys.executable, "-c", "import app"], cwd=Path(project.__file__).parent, env=env, check=True)
        with closing(sqlite3.connect(path)) as connection:
            self.assertEqual(connection.execute("SELECT title FROM tasks").fetchone()[0], "Existing task")
            self.assertEqual(connection.execute("SELECT version FROM schema_version").fetchone()[0], 7)

if __name__ == "__main__":
    unittest.main()


