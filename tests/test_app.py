import os
from pathlib import Path
import tempfile
import unittest
import sqlite3
from contextlib import closing
import subprocess
import sys

# Tests always use a disposable database inside this project.
TEMP = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
os.environ.pop("DATABASE_URL", None)
os.environ["MYLIFE_DATABASE"] = str(Path(TEMP.name) / "test.db")
import app as project

def tearDownModule():
    with project.app.app_context():
        project.db.session.remove()
        project.db.engine.dispose()
    TEMP.cleanup()

class ApplicationTests(unittest.TestCase):
    def setUp(self):
        self.client = project.app.test_client()

    def test_wsgi_entry_point(self):
        from wsgi import application
        self.assertIs(application, project.app)
        self.assertEqual(application.test_client().get("/health").status_code, 200)
        self.assertEqual(application.test_client().get("/").status_code, 200)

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
                    payload[name] = spec["choices"][0] if spec["choices"] else "Test record"
                elif spec["kind"] == "money":
                    payload[name] = "12.50"
            response = self.client.post("/record/" + key, data=payload)
            self.assertEqual(response.status_code, 200, (key, response.data))
            with project.app.app_context():
                ident = project.TABLES[key].query.order_by(project.TABLES[key].id.desc()).first().id
            self.assertEqual(self.client.post(f"/record/{key}/{ident}", data=payload).status_code, 200)
            self.assertEqual(self.client.post(f"/delete/{key}/{ident}").status_code, 200)

    def test_checkin_and_persistence(self):
        self.client.post("/record/habits", data={"name":"Read","kind":"Positive"})
        with project.app.app_context():
            ident = project.TABLES["habits"].query.order_by(project.TABLES["habits"].id.desc()).first().id
        self.assertEqual(self.client.post(f"/check/{ident}").status_code, 200)
        self.assertTrue(self.client.get(f"/history/{ident}").json[0]["completed"])
        with project.app.app_context():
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
        for path in ("/sw.js", "/static/manifest.webmanifest", "/static/offline.html", "/static/app-icon-192.png", "/static/app-icon-512.png"):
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
            self.assertEqual(connection.execute("SELECT version FROM schema_version").fetchone()[0], 3)

if __name__ == "__main__":
    unittest.main()


