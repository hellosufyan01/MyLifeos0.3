"""User A and user B each hold realistic data in all 13 modules. B attacks A."""
import io
import json
import re
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import support
from support import project

from ownership import Owned, OwnershipError

db = project.db
TODAY = date.today().isoformat()
MODULES = {
    "dashboard": [], "habits": ["habits"], "tasks": ["tasks"],
    "finances": ["expenses", "income", "budgets"], "goals": ["goals"], "analytics": [],
    "fitness": ["fitness"], "nutrition": ["nutrition"], "study": ["study"], "sleep": ["sleep"],
    "mood": ["mood", "journal"], "routine": ["routine"], "settings": [],
}
PEOPLE = {
    "ALPHA": dict(expense="4321.00", income="98765.00", study=95, fitness=47, progress=60, water=900),
    "BRAVO": dict(expense="150.00", income="2000.00", study=20, fitness=15, progress=10, water=250),
}
GLOBAL_TABLES = {"users", "auth_sessions", "password_resets", "email_confirmations", "auth_attempts", "schema_version",
                 "legacy_claim",
                 # Pre-account tables, kept only so their data is not lost. No route reads them.
                 "preference", "planner_mobile_operations", "change_version"}


def sample(who):
    n = PEOPLE[who]
    return {
        "habits": dict(name=f"{who} morning walk", category="Health", kind="Positive"),
        "tasks": dict(title=f"{who} file tax return", category="Admin", priority="High", due=TODAY),
        "expenses": dict(title=f"{who} pharmacy", amount=n["expense"], category="Health",
                         payment="UPI", day=TODAY),
        "income": dict(title=f"{who} salary", amount=n["income"], category="Job", day=TODAY),
        "budgets": dict(title=date.today().strftime("%Y-%m"), amount="50000" if who == "ALPHA" else "9000"),
        "goals": dict(title=f"{who} run 10k", period="Monthly", progress=str(n["progress"]), status="Active"),
        "fitness": dict(title=f"{who} deadlift", sets="3", reps="8", minutes=str(n["fitness"]), day=TODAY),
        "nutrition": dict(title=f"{who} dal and rice", protein="24", water="500", day=TODAY),
        "study": dict(title=f"{who} statistics", topic="Regression", minutes=str(n["study"]), day=TODAY),
        "sleep": dict(title=f"{who} night", bed="2026-01-01T23:00", wake="2026-01-02T06:30", day=TODAY),
        "mood": dict(title="Good" if who == "ALPHA" else "Low", stress="2", energy="4",
                     notes=f"{who} private feelings", day=TODAY),
        "journal": dict(title=f"{who} diary", notes=f"{who} secret journal entry", day=TODAY),
        "routine": dict(title=f"{who} stretch", start=TODAY + "T07:00", end=TODAY + "T07:30"),
    }


def person(who):
    """Create an account and fill every module and planner feature."""
    user_id, email = support.create_user(support.new_email(who.lower()))
    client = support.login(email)
    ids = {}
    for key, values in sample(who).items():
        response = client.post(f"/api/v1/records/{key}",
                               json={"values": values, "operation_id": "create-" + key})
        assert response.status_code == 200, (key, response.json)
        ids[key] = response.json["id"]

    def post(path, **body):
        response = client.post(path, **body)
        assert response.status_code in (200, 201), (path, response.status_code, response.data)
        return response.json

    post(f"/check/{ids['habits']}")
    post("/preferences", data={"name": who + " Person"})
    post("/dashboard-widgets", data={"widgets": list(project.WIDGETS)})
    ids["water"] = post("/api/v1/planner/water", json={"ml": PEOPLE[who]["water"], "day": TODAY})["id"]
    ids["reminders"] = post("/api/v1/planner/reminders", json={
        "title": who + " take medicine", "category": "Medicine", "zone": "UTC", "repeat": "daily",
        "when": "2000-01-01T08:00", "operation_id": "shared-reminder-op"})["id"]
    ids["series"] = post("/api/v1/planner/series", json={
        "title": who + " water plants", "frequency": "weekly", "day": TODAY})["id"]
    ids["subtasks"] = post("/api/v1/planner/subtasks",
                           json={"task_id": ids["tasks"], "title": who + " gather receipts"})["id"]
    planner = client.get("/api/v1/planner").json
    ids["notices"] = planner["notices"][0]["id"]
    return dict(id=user_id, email=email, client=client, ids=ids)


def setUpModule():
    global A, B
    A, B = person("ALPHA"), person("BRAVO")


def export_of(user):
    return user["client"].get("/export").json


def buckets(client, period="daily"):
    page = client.get("/page/analytics?period=" + period).get_data(as_text=True)
    return json.loads(re.search(r'<script type="application/json" id="buckets">(.*?)</script>', page).group(1))


def backup_text(content):
    """Every table and value in a backup file, as text."""
    with tempfile.TemporaryDirectory(dir=support.ROOT) as temp:
        path = Path(temp) / "b.db"
        path.write_bytes(content)
        with closing(sqlite3.connect(path)) as connection:
            return "\n".join(connection.iterdump())


class ModuleIsolationTests(unittest.TestCase):
    """One test per module, so a missing module is obvious in the output."""

    def assert_private(self, module):
        path = "/" if module == "dashboard" else "/page/" + module
        for query in ("", "?q=ALPHA", "?day=" + TODAY, "?new=1"):
            page = B["client"].get(path + query)
            self.assertEqual(page.status_code, 200, (module, query))
            text = page.get_data(as_text=True)
            # The search box echoes the query, so look for A's record text.
            for value in ("ALPHA ", A["email"]):
                self.assertNotIn(value, text, (module, query))
        for key in MODULES[module]:
            self.check_records(key)

    def check_records(self, key):
        client, ident = B["client"], A["ids"][key]
        before = A["client"].get(f"/api/v1/records/{key}").json
        record = next(r for r in before if r["id"] == ident)
        mine = client.get(f"/api/v1/records/{key}").json
        # B may also hold tasks generated by B's own recurring series.
        self.assertIn(B["ids"][key], [r["id"] for r in mine], key)
        self.assertNotIn(ident, [r["id"] for r in mine], key)
        self.assertNotIn("ALPHA", json.dumps(mine))
        stolen = dict(sample("BRAVO")[key], user_id=A["id"])
        # Read, update and delete through both the web and the app APIs.
        self.assertEqual(client.post(f"/record/{key}/{ident}", data=stolen).status_code, 404, key)
        self.assertEqual(client.post(f"/delete/{key}/{ident}").status_code, 404, key)
        for number, body in enumerate((
                {"values": stolen, "expected": record}, {"delete": True, "expected": record},
                {"values": stolen, "user_id": A["id"]})):
            body["operation_id"] = f"attack-{key}-{number}"
            response = client.post(f"/api/v1/records/{key}/{ident}", json=body)
            self.assertEqual(response.status_code, 404, (key, response.json))
            self.assertNotIn("ALPHA", response.get_data(as_text=True))
        self.assertEqual(A["client"].get(f"/api/v1/records/{key}").json, before, key)

    def test_dashboard(self):
        self.assert_private("dashboard")
        with support.as_user(B["id"]):
            data = project.overview()
        self.assertEqual(data["weekly"], 150)
        self.assertEqual([h["id"] for h in data["habits"]], [B["ids"]["habits"]])
        self.assertEqual(data["highlights"]["Meals logged"], 1)
        self.assertNotIn("ALPHA", json.dumps(data["recent"]) + json.dumps(data["upcoming"]))

    def test_habits(self):
        self.assert_private("habits")
        client, ident = B["client"], A["ids"]["habits"]
        self.assertEqual(client.post(f"/check/{ident}").status_code, 404)
        self.assertEqual(client.get(f"/history/{ident}").status_code, 404)
        self.assertEqual({c["habit_id"] for c in client.get("/api/v1/checkins").json}, {B["ids"]["habits"]})
        self.assertEqual([h["id"] for h in client.get("/api/v1/habits").json], [B["ids"]["habits"]])
        response = client.post("/api/v1/checkins", json={
            "habit_id": ident, "day": TODAY, "expected": True, "completed": False, "operation_id": "steal-check"})
        self.assertEqual(response.status_code, 404)
        self.assertTrue(A["client"].get(f"/history/{ident}").json[0]["completed"])

    def test_tasks(self):
        self.assert_private("tasks")
        client, ident = B["client"], A["ids"]["tasks"]
        listed = client.get("/api/v1/tasks").json
        self.assertNotIn("ALPHA", json.dumps(listed))
        self.assertEqual(client.post(f"/api/v1/tasks/{ident}/complete", json={}).status_code, 404)
        response = client.post("/api/v1/planner/subtasks", json={"task_id": ident, "title": "intrusion"})
        self.assertEqual(response.status_code, 400)
        mine = next(t for t in A["client"].get("/api/v1/tasks").json if t["id"] == ident)
        self.assertFalse(mine["completed"])
        self.assertEqual([s["title"] for s in mine["subtasks"]], ["ALPHA gather receipts"])

    def test_finances(self):
        self.assert_private("finances")
        page = B["client"].get("/page/finances").get_data(as_text=True)
        for value in ("₹2000.00", "₹150.00", "₹8850.00"):
            self.assertIn(value, page)
        for value in ("4321", "98765"):
            self.assertNotIn(value, page)

    def test_goals(self):
        self.assert_private("goals")
        self.assertEqual(B["client"].get(f"/goal-history/{A['ids']['goals']}").status_code, 404)
        self.assertEqual(A["client"].get(f"/goal-history/{A['ids']['goals']}").json[0]["progress"], 60)

    def test_analytics(self):
        for period in ("daily", "weekly", "monthly", "yearly"):
            data = buckets(B["client"], period)
            totals = {k: sum(b[k] for b in data) for k in ("expenses", "income", "study", "fitness", "habits")}
            self.assertEqual(totals, dict(expenses=150, income=2000, study=20, fitness=15, habits=1), period)
        self.assertEqual(buckets(B["client"])[0]["goals"], 10)
        self.assertEqual(buckets(A["client"])[0]["expenses"], 4321)

    def test_fitness(self):
        self.assert_private("fitness")

    def test_nutrition(self):
        self.assert_private("nutrition")

    def test_study(self):
        self.assert_private("study")

    def test_sleep(self):
        self.assert_private("sleep")

    def test_mood_and_journal(self):
        self.assert_private("mood")

    def test_one_tap_completion_and_budget_check_stay_inside_the_account(self):
        for key in ("tasks", "routine"):
            path = f"/complete/{key}/{A['ids'][key]}"
            before = A["client"].get(f"/api/v1/records/{key}").json
            self.assertEqual(B["client"].post(path).status_code, 404)
            self.assertEqual(A["client"].get(f"/api/v1/records/{key}").json, before)
        # Both people already hold a budget for this month, so neither blocked the other.
        month = date.today().strftime("%Y-%m")
        for user in (A, B):
            self.assertEqual([b["title"] for b in user["client"].get("/api/v1/records/budgets").json], [month])

    def test_finance_csv_holds_only_the_callers_records(self):
        text = B["client"].get("/export/finances.csv").get_data(as_text=True)
        self.assertIn("BRAVO", text)
        self.assertNotIn("ALPHA", text)
        self.assertNotIn("50000", text)

    def test_daily_routine(self):
        self.assert_private("routine")

    def test_settings(self):
        self.assert_private("settings")
        client = B["client"]
        snapshot = client.get("/api/v1/settings").json
        self.assertEqual(snapshot["name"], "BRAVO Person")
        client.post("/preferences", data={"name": "BRAVO renamed", "user_id": A["id"]})
        client.post("/preferences", data={"name": "BRAVO Person"})
        self.assertEqual(A["client"].get("/api/v1/settings").json["name"], "ALPHA Person")


class PlannerAndSharedServiceTests(unittest.TestCase):
    def test_planner_items_are_private(self):
        client = B["client"]
        data = client.get("/api/v1/planner").json
        self.assertNotIn("ALPHA", json.dumps(data))
        # 250 ml logged on its own and 500 ml with a meal.
        self.assertEqual(data["water_ml"], 750)
        before = A["client"].get("/api/v1/planner").json
        for kind in ("water", "reminders", "series", "subtasks", "notices"):
            for body in ({}, {"delete": True}, {"edit": True, "title": "x"}, {"enabled": False}):
                response = client.post(f"/api/v1/planner/{kind}/{A['ids'][kind]}", json=body)
                self.assertEqual(response.status_code, 404, (kind, body))
        self.assertEqual(A["client"].get("/api/v1/planner").json, before)

    def test_responses_do_not_expose_owner_ids(self):
        client = B["client"]
        response = client.post("/api/v1/planner/water", json={"ml": 1, "day": "2001-01-01", "user_id": A["id"]})
        self.assertNotIn("user_id", response.json["record"])
        self.assertNotIn("user_id", json.dumps(export_of(B)))
        self.assertFalse(any(w["day"] == "2001-01-01"
                             for w in A["client"].get("/api/v1/planner").json["water_history"]))

    def test_operation_ids_are_scoped_to_their_owner(self):
        for user, title in ((A, "ALPHA queued"), (B, "BRAVO queued")):
            body = {"title": title, "operation_id": "same-operation-id"}
            response = user["client"].post("/api/v1/tasks", json=body)
            self.assertEqual(response.status_code, 201, response.json)
        titles = [t["title"] for t in B["client"].get("/api/v1/tasks").json]
        self.assertIn("BRAVO queued", titles)
        self.assertNotIn("ALPHA queued", titles)

    def test_revision_counter_is_per_user(self):
        revision = lambda user: user["client"].get("/api/v1/revision").json["version"]
        a, b = revision(A), revision(B)
        B["client"].post("/api/v1/planner/water", json={"ml": 1, "day": "2002-02-02"})
        self.assertEqual(revision(A), a)
        self.assertGreater(revision(B), b)

    def test_json_export_holds_only_the_callers_records(self):
        data = export_of(B)
        self.assertNotIn("ALPHA", json.dumps(data))
        self.assertIn("BRAVO secret journal entry", json.dumps(data))
        for key in project.TABLES:
            self.assertIn(B["ids"][key], [r["id"] for r in data[key]], key)
        for name in ("checkins", "goal_progress", "preferences", "planner_water", "planner_reminders",
                     "planner_notices", "planner_repeat_tasks", "planner_occurrences",
                     "planner_subtasks", "planner_mobile_operations"):
            self.assertTrue(data[name], name)
        self.assertNotIn("password", json.dumps(data))

    def test_backup_holds_only_the_callers_records(self):
        text = backup_text(B["client"].get("/backup").data)
        self.assertIn("BRAVO secret journal entry", text)
        for value in ("ALPHA", A["email"], B["email"], "password_hash", "token_hash", "auth_sessions", "user_id"):
            self.assertNotIn(value, text, value)

    def test_scheduler_keeps_each_users_work_separate(self):
        first, second = person("ALPHA"), person("BRAVO")
        due = (datetime.now(timezone.utc) - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M")
        # Water is counted on the reminder's own day, and this reminder uses UTC.
        utc_day = datetime.now(timezone.utc).date().isoformat()
        first["client"].post("/api/v1/planner/water", json={"ml": 2000, "day": utc_day})
        second["client"].post("/api/v1/planner/water", json={"ml": 250, "day": utc_day})
        water = {"title": "Drink", "category": "Water", "zone": "UTC", "repeat": "once",
                 "when": due, "water_target": 1500}
        for user in (first, second):
            self.assertEqual(user["client"].post("/api/v1/planner/reminders", json=water).status_code, 200)
        self.assertEqual(second["client"].post("/api/v1/planner/series", json={
            "title": "Only second", "frequency": "daily", "day": TODAY}).status_code, 200)
        with project.app.app_context():
            project.app.extensions["planner_tick"]()
        titles = lambda user: [n["title"] for n in user["client"].get("/api/v1/planner").json["notices"]]
        # The first user already met the target. That must not silence the second.
        self.assertNotIn("Drink", titles(first))
        self.assertIn("Drink", titles(second))
        self.assertNotIn("Only second", json.dumps(first["client"].get("/api/v1/tasks").json))
        self.assertIn("Only second", json.dumps(second["client"].get("/api/v1/tasks").json))


class AccountDeletionTests(unittest.TestCase):
    def test_deleting_an_account_erases_only_that_account(self):
        support.clear_rate_limits()
        gone = person("ALPHA")
        backup = gone["client"].get("/backup").data
        restored = gone["client"].post("/restore", data={"backup": (io.BytesIO(backup), "b.db")})
        self.assertEqual(restored.status_code, 200)
        with project.app.app_context():
            folder = project.backup_folder()
        self.assertTrue(list(folder.glob(f"pre-restore-user{gone['id']}-*.db")))
        others = [export_of(user) for user in (A, B)]

        def owned_rows():
            with project.app.app_context(), db.engine.connect() as connection:
                return {table.name: connection.execute(db.select(db.func.count()).select_from(table)
                                                       .where(table.c.user_id == gone["id"])).scalar()
                        for table in db.metadata.sorted_tables if "user_id" in table.c}
        self.assertGreater(sum(owned_rows().values()), 15)
        wrong = [dict(email=B["email"], current=support.PASSWORD), dict(email=gone["email"], current="wrong"),
                 dict(email=gone["email"])]
        for body in wrong:
            self.assertEqual(gone["client"].post("/api/v1/auth/delete-account", json=body).status_code, 400)
        kept = owned_rows()
        self.assertGreater(sum(kept.values()), 15)
        done = gone["client"].post("/api/v1/auth/delete-account",
                                   data=dict(email=gone["email"], current=support.PASSWORD))
        self.assertEqual(done.status_code, 200, done.data)
        self.assertEqual(set(owned_rows().values()), {0})
        self.assertFalse(list(folder.glob(f"pre-restore-user{gone['id']}-*.db")))
        self.assertEqual(gone["client"].get("/").status_code, 302)
        self.assertEqual([export_of(user) for user in (A, B)], others)
        # The address is free again, but the new account must not inherit the old id.
        new_id, _ = support.create_user(gone["email"])
        self.assertNotEqual(new_id, gone["id"])


class RestoreTests(unittest.TestCase):
    def restore(self, user, content):
        return user["client"].post("/restore", data={"backup": (io.BytesIO(content), "backup.db")})

    def edited(self, content, *statements):
        with tempfile.TemporaryDirectory(dir=support.ROOT) as temp:
            path = Path(temp) / "crafted.db"
            path.write_bytes(content)
            with closing(sqlite3.connect(path)) as connection:
                for statement in statements:
                    connection.execute(statement)
                connection.commit()
            return path.read_bytes()

    def test_restoring_someone_elses_file_only_changes_your_own_account(self):
        victim, attacker = person("ALPHA"), person("BRAVO")
        before = export_of(victim)
        crafted = self.edited(
            victim["client"].get("/backup").data,
            "ALTER TABLE journal ADD COLUMN user_id INTEGER",
            f"UPDATE journal SET user_id={int(victim['id'])}")
        self.assertEqual(self.restore(attacker, crafted).status_code, 200)
        self.assertEqual(export_of(victim), before)
        after = export_of(attacker)
        self.assertIn("ALPHA secret journal entry", json.dumps(after))
        self.assertNotIn(victim["ids"]["journal"], [r["id"] for r in after["journal"]])

    def test_round_trip_keeps_relationships(self):
        user = person("ALPHA")
        content = user["client"].get("/backup").data
        self.assertEqual(self.restore(user, content).status_code, 200)
        data = export_of(user)
        habit, goal, task = data["habits"][0]["id"], data["goals"][0]["id"], None
        task = next(t["id"] for t in data["tasks"] if t["title"] == "ALPHA file tax return")
        self.assertEqual(data["checkins"][0]["habit_id"], habit)
        self.assertEqual(data["goal_progress"][0]["goal_id"], goal)
        self.assertEqual(data["planner_subtasks"][0]["task_id"], task)
        reminder = data["planner_reminders"][0]["id"]
        self.assertEqual(data["planner_notices"][0]["reminder_id"], reminder)
        self.assertTrue(data["planner_notices"][0]["occurrence"].startswith(f"{reminder}:"))
        self.assertEqual(data["planner_occurrences"][0]["series_id"], data["planner_repeat_tasks"][0]["id"])
        self.assertIn("ALPHA Person", json.dumps(data["preferences"]))
        saved = list((support.Path(support.TEMP.name) / "backups").glob(f"pre-restore-user{user['id']}-*.db"))
        if support.USES_SQLITE:
            self.assertTrue(saved)

    def test_a_server_database_with_several_accounts_is_refused(self):
        user = person("BRAVO")
        before = export_of(user)
        crafted = self.edited(user["client"].get("/backup").data,
                              "CREATE TABLE users (id INTEGER PRIMARY KEY)", "INSERT INTO users VALUES (1), (2)")
        self.assertEqual(self.restore(user, crafted).status_code, 400)
        self.assertEqual(export_of(user), before)

    def test_only_recent_safety_copies_are_kept(self):
        user = person("BRAVO")
        content = user["client"].get("/backup").data
        with mock.patch.object(project, "SAFETY_COPIES", 2):
            for _ in range(4):
                self.assertEqual(self.restore(user, content).status_code, 200)
        folder = (support.Path(support.TEMP.name) if support.USES_SQLITE else support.ROOT) / "backups"
        copies = list(folder.glob(f"pre-restore-user{user['id']}-*.db"))
        self.assertEqual(len(copies), 2)
        for path in copies:
            path.unlink()

    def test_hostile_files_are_rejected_without_changes(self):
        user = person("BRAVO")
        before = export_of(user)
        good = user["client"].get("/backup").data
        cases = {
            "not a database": b"hello",
            "broken reference": self.edited(good, f"UPDATE planner_subtasks SET task_id={int(A['ids']['tasks'])}"),
            "bad date": self.edited(good, "UPDATE journal SET day='not-a-date'"),
            "bad zone": self.edited(good, "UPDATE planner_reminders SET zone='Mars/Base'"),
            "view": self.edited(good, "DROP TABLE mood", "CREATE VIEW mood AS SELECT * FROM journal"),
            "duplicate": self.edited(good, "INSERT INTO checkin (id, habit_id, day, completed) "
                                           "SELECT id + 1000, habit_id, day, completed FROM checkin"),
            "future version": self.edited(good, "UPDATE schema_version SET version=99"),
        }
        for name, content in cases.items():
            self.assertEqual(self.restore(user, content).status_code, 400, name)
            self.assertEqual(export_of(user), before, name)


    def test_a_file_that_never_finishes_reading_is_refused(self):
        user = person("BRAVO")
        before = export_of(user)
        endless = ("WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM n) "
                   "SELECT 1 AS id, count(*) AS version FROM n")
        crafted = self.edited(user["client"].get("/backup").data,
                              "DROP TABLE schema_version", "CREATE VIEW schema_version AS " + endless)
        started = time.monotonic()
        self.assertEqual(self.restore(user, crafted).status_code, 400)
        self.assertLess(time.monotonic() - started, 5)
        self.assertEqual(export_of(user), before)


    def test_expressions_in_an_uploaded_file_cannot_tie_up_the_server(self):
        user = person("BRAVO")
        good = user["client"].get("/backup").data
        # One evaluation takes a good fraction of a second and cannot be interrupted.
        slow = "instr(zeroblob(400000), CAST(zeroblob(200000)||x'01' AS BLOB))"
        per_row = slow.replace("zeroblob(200000)", "zeroblob(200000+0*id)")
        rows = ("WITH RECURSIVE n(i) AS (SELECT 100 UNION ALL SELECT i+1 FROM n WHERE i<111) "
                "INSERT INTO journal (id, title, created) SELECT i, 'x', '2026-01-01 00:00:00' FROM n")
        # An integrity check would evaluate this index again for every row.
        indexed = self.edited(good, rows, f"CREATE INDEX slow ON journal ({per_row})")
        generated = [self.edited(good, f"ALTER TABLE {table} ADD COLUMN extra INTEGER AS ({slow}) VIRTUAL")
                     for table in ("journal", "preference", "schema_version")]
        before = export_of(user)
        for content in generated:
            started = time.monotonic()
            self.assertEqual(self.restore(user, content).status_code, 400)
            self.assertLess(time.monotonic() - started, 5)
            self.assertEqual(export_of(user), before)
        started = time.monotonic()
        self.assertEqual(self.restore(user, indexed).status_code, 200)
        self.assertLess(time.monotonic() - started, 5)


class GuardTests(unittest.TestCase):
    def test_every_table_is_private_or_listed_as_shared(self):
        private = {m.local_table.name for m in db.Model.registry.mappers if issubclass(m.class_, Owned)}
        self.assertEqual(set(db.metadata.tables) - private, GLOBAL_TABLES)
        for name in private:
            self.assertIn("user_id", db.metadata.tables[name].columns, name)

    def test_unfiltered_queries_are_still_scoped(self):
        with support.as_user(B["id"]):
            for key, model in project.TABLES.items():
                self.assertEqual({row.user_id for row in model.query.all()}, {B["id"]}, key)
                db.session.remove()
                self.assertIsNone(db.session.get(model, A["ids"][key]), key)
                self.assertEqual(model.query.filter_by(id=A["ids"][key]).count(), 0, key)

    def test_counts_and_totals_are_scoped(self):
        water = project.db.metadata.tables["planner_water"]
        model = next(m.class_ for m in db.Model.registry.mappers if m.local_table is water)
        with support.as_user(B["id"]):
            for private in [*project.TABLES.values(), project.Checkin, model]:
                self.assertEqual(private.query.count(), len(private.query.all()), private.__name__)
            self.assertEqual(db.session.query(db.func.sum(model.ml)).filter(model.day == TODAY).scalar(), 250)

    def test_no_user_means_no_access(self):
        with project.app.app_context():
            for model in (project.TABLES["journal"], project.Checkin, project.UserPreference):
                with self.assertRaises(OwnershipError):
                    model.query.all()
                with self.assertRaises(OwnershipError):
                    model.query.count()
            db.session.add(project.TABLES["tasks"](title="ownerless"))
            with self.assertRaises(OwnershipError):
                db.session.commit()
            db.session.rollback()

    def test_writes_across_users_are_refused(self):
        model = project.TABLES["journal"]
        with support.as_user(A["id"]):
            row = model.query.filter_by(id=A["ids"]["journal"]).first()
            db.session.expunge(row)
        with support.as_user(B["id"]):
            db.session.add(row)
            row.notes = "overwritten"
            with self.assertRaises(OwnershipError):
                db.session.commit()
            db.session.rollback()
            self.assertEqual(model.query.filter_by(id=A["ids"]["journal"]).delete(), 0)
            db.session.commit()
        with support.as_user(A["id"]):
            self.assertIn("ALPHA secret", model.query.filter_by(id=A["ids"]["journal"]).first().notes)


if __name__ == "__main__":
    unittest.main()
