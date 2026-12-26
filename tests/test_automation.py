"""Routine templates, quick entry, bulk actions, reports and suggestions."""
import io
import json
import unittest
from datetime import date, datetime, timedelta

import support
from ownership import acting_as
from support import project

TODAY = date.today()
DAY = TODAY.isoformat()


class AutomationTests(unittest.TestCase):
    def setUp(self):
        self.user_id, email = support.create_user()
        self.client = support.login(email)
        self.other = support.login(support.create_user()[1])

    def records(self, key, client=None):
        return (client or self.client).get("/api/v1/records/" + key).json

    def add(self, key, client=None, **values):
        response = (client or self.client).post("/record/" + key, data=values)
        self.assertEqual(response.status_code, 200, response.data)
        return self.records(key, client)[0]["id"]

    def template(self, name="Weekday"):
        self.add("routine", title="Walk", category="Health", start="2030-01-07T06:30", end="2030-01-07T07:00",
                 completed="on")
        self.add("routine", title="Night shift", start="2030-01-07T23:00", end="2030-01-08T01:00")
        self.add("routine", title="No end", start="2030-01-07T12:00")
        response = self.client.post("/routine-templates", data={"name": name, "day": "2030-01-07"})
        self.assertEqual(response.status_code, 200, response.json)
        return self.client.get("/export").json["routine_templates"][0]["id"]

    def activities(self, day):
        return sorted((r["title"], r["start"], r["end"], r["completed"])
                      for r in self.records("routine") if (r["start"] or "").startswith(day))

    def tick(self):
        with project.app.app_context():
            project.app.extensions["planner_tick"]()

    def test_template_fills_another_day_once(self):
        ident = self.template()
        for _ in range(2):
            self.assertEqual(self.client.post(f"/routine-templates/{ident}/apply", data={"day": "2030-02-28"}).status_code, 200)
        self.assertEqual(self.activities("2030-02-28"), [
            ("Night shift", "2030-02-28T23:00", "2030-03-01T01:00", False),
            ("No end", "2030-02-28T12:00", None, False),
            ("Walk", "2030-02-28T06:30", "2030-02-28T07:00", False)])
        self.client.post(f"/routine-templates/{ident}/delete")
        self.assertEqual(len(self.activities("2030-02-28")), 3)

    def test_template_input_is_checked(self):
        ident = self.template()
        for body in ({"name": "", "day": "2030-01-07"}, {"name": "Weekday", "day": "2030-01-07"},
                     {"name": "x" * 81, "day": "2030-01-07"}, {"name": "Empty", "day": "2031-01-01"},
                     {"name": "Bad", "day": "tomorrow"}):
            self.assertEqual(self.client.post("/routine-templates", data=body).status_code, 400, body)
        for day in ("soon", "9999-12-31"):
            response = self.client.post(f"/routine-templates/{ident}/apply", data={"day": day})
            self.assertEqual(response.status_code, 400)
        self.assertEqual(self.activities("9999"), [])
        self.assertEqual(self.client.post(f"/routine-templates/{ident}/explode").status_code, 404)

    def test_template_is_added_by_itself_once_on_chosen_days(self):
        ident = self.template()
        other_day = str((TODAY.weekday() + 1) % 7)
        self.client.post(f"/routine-templates/{ident}/weekdays", data={"weekdays": other_day})
        self.tick()
        self.assertEqual(self.activities(DAY), [])
        self.client.post(f"/routine-templates/{ident}/weekdays", data={"weekdays": [str(TODAY.weekday()), "9"]})
        self.tick()
        self.assertEqual(len(self.activities(DAY)), 3)
        # Something the person removes is not put back on the same day.
        walk = next(r["id"] for r in self.records("routine") if r["title"] == "Walk" and r["start"].startswith(DAY))
        self.client.post(f"/delete/routine/{walk}")
        self.tick()
        self.assertEqual(len(self.activities(DAY)), 2)
        self.assertEqual(self.records("routine", self.other), [])

    def test_templates_travel_in_a_backup(self):
        self.template()
        backup = self.client.get("/backup").data

        restored = self.other.post("/restore", data={"backup": (io.BytesIO(backup), "b.db")})
        self.assertEqual(restored.status_code, 200, restored.data)
        mine, theirs = (c.get("/export").json["routine_templates"][0] for c in (self.client, self.other))
        self.assertEqual((mine["name"], mine["items"]), (theirs["name"], theirs["items"]))

    def test_quick_water_and_meal_water_are_one_total(self):
        self.assertEqual(self.client.post("/quick/water", data={"ml": "250"}).status_code, 200)
        self.add("nutrition", title="Soup", water="300", day=DAY)
        self.assertEqual(self.client.get("/api/v1/planner?day=" + DAY).json["water_ml"], 550)
        self.assertIn(b"550 ml", self.client.get("/").data)
        for bad in ("", "0", "-5", "99999", "lots"):
            self.assertEqual(self.client.post("/quick/water", data={"ml": bad}).status_code, 400)

    def test_repeated_expenses_are_offered_again(self):
        for _ in range(2):
            self.add("expenses", title="Metro card", amount="40", category="Transport", day=DAY)
        self.add("expenses", title="Laptop", amount="50000", day=DAY)
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("Metro card · ₹40", page)
        self.assertNotIn("Laptop · ₹", page)

    def test_bulk_actions(self):
        ids = [self.add("tasks", title=f"T{n}") for n in range(3)]
        self.assertEqual(self.client.post("/bulk/tasks", data={"ids": ids[:2], "action": "complete"}).status_code, 200)
        done = {r["id"]: (r["completed"], r["completed_on"]) for r in self.records("tasks")}
        self.assertEqual([done[i] for i in ids], [(True, DAY), (True, DAY), (False, None)])
        self.client.post("/bulk/tasks", data={"ids": ids, "action": "move", "day": "2031-03-04"})
        self.assertEqual({r["due"] for r in self.records("tasks")}, {"2031-03-04"})
        habit = self.add("habits", name="Read")
        self.client.post(f"/check/{habit}")
        self.client.post("/bulk/habits", data={"ids": [habit], "action": "delete"})
        self.assertEqual(self.client.get("/export").json["checkins"], [])
        for key, body, status in (("tasks", {"action": "complete"}, 400), ("tasks", {"ids": ["x"], "action": "delete"}, 400),
                                  ("tasks", {"ids": ids, "action": "move", "day": "never"}, 400),
                                  ("habits", {"ids": ids, "action": "complete"}, 404),
                                  ("expenses", {"ids": ids, "action": "move", "day": DAY}, 404),
                                  ("users", {"ids": [1], "action": "delete"}, 404)):
            self.assertEqual(self.client.post("/bulk/" + key, data=body).status_code, status, (key, body))

    def test_bulk_never_reaches_another_account(self):
        mine, theirs = self.add("tasks", title="Mine"), self.add("tasks", self.other, title="Theirs")
        response = self.client.post("/bulk/tasks", data={"ids": [mine, theirs], "action": "delete"})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(len(self.records("tasks")), 1)
        self.assertEqual(len(self.records("tasks", self.other)), 1)
        ident = self.template()
        for action in ("apply", "weekdays", "delete"):
            self.assertEqual(self.other.post(f"/routine-templates/{ident}/{action}").status_code, 404)
        self.assertNotIn(b"Mine", self.other.get("/reports").data)

    def test_reports_compare_with_the_period_before(self):
        earlier = (TODAY - timedelta(days=8)).isoformat()
        self.add("expenses", title="Now", amount="1200", day=DAY)
        self.add("expenses", title="Before", amount="345.50", day=earlier)
        self.add("study", title="Maths", minutes="90", day=DAY)
        weekly = self.client.get("/reports?period=weekly").get_data(as_text=True)
        for text in ("₹1,200.00", "₹345.50", "1 h 30 min"):
            self.assertIn(text, weekly)
        self.assertNotIn("₹345.50", self.client.get("/reports").get_data(as_text=True))
        self.assertIn("₹345.50", self.client.get("/reports?day=" + earlier).get_data(as_text=True))
        for bad in ("soon", "0001-01-01"):
            self.assertEqual(self.client.get("/reports?day=" + bad).status_code, 400)

    def test_suggestions_follow_the_records(self):
        def shown():
            return self.client.get("/reports").get_data(as_text=True)
        self.assertNotIn("Suggestions", shown())
        self.add("tasks", title="Late", due=(TODAY - timedelta(days=1)).isoformat())
        self.add("tasks", title="Undated", priority="High")
        self.add("expenses", title="Big", amount="900", day=DAY)
        page = shown()
        for text in ("1 task is overdue", "“Undated” is high priority", "Set a budget"):
            self.assertIn(text, page)
        self.add("budgets", title=TODAY.strftime("%Y-%m"), amount="500")
        self.assertIn("₹400 over the budget", shown())

    def test_earlier_entries_are_offered_while_typing(self):
        self.add("expenses", title="Chai <b>", amount="15", category="Food", day=DAY)
        page = self.client.get("/page/finances").get_data(as_text=True)
        self.assertIn('<option value="Chai &lt;b&gt;">', page)
        self.assertIn('list="known-expenses-category"', page)

    # ---- goal progress -------------------------------------------------
    def goal(self, **values):
        ident = self.add("goals", title="Learn guitar", **values)
        return next(g for g in self.records("goals") if g["id"] == ident)

    def tick_milestone(self, goal, number, client=None, status=200):
        response = (client or self.client).post(f"/goals/{goal['id']}/milestones", data={"number": number})
        self.assertEqual(response.status_code, status, response.data)
        return next(g for g in self.records("goals") if g["id"] == goal["id"])

    def test_progress_follows_ticked_milestones(self):
        goal = self.goal(progress="10", milestones="Buy strings\r\n\r\nFirst chord\nFirst song")
        self.assertEqual(goal["progress"], 10)
        goal = self.tick_milestone(goal, 1)
        self.assertEqual((goal["progress"], goal["milestones"]), (33, "[ ] Buy strings\n[x] First chord\n[ ] First song"))
        for number in (0, 2):
            goal = self.tick_milestone(goal, number)
        self.assertEqual(goal["progress"], 100)
        self.assertEqual(self.tick_milestone(goal, 0)["progress"], 67)
        history = [item["progress"] for item in self.client.get(f"/goal-history/{goal['id']}").json]
        self.assertEqual(sorted(history), [10, 33, 67, 67, 100])

    def test_editing_a_goal_keeps_progress_in_step(self):
        goal = self.goal(milestones="[x] One\n[ ] Two", progress="90")
        self.assertEqual(goal["progress"], 50)
        self.client.post(f"/record/goals/{goal['id']}", data={"title": "Learn guitar", "progress": "5", "milestones": "[x] One"})
        self.assertEqual(self.records("goals")[0]["progress"], 100)
        self.client.post(f"/record/goals/{goal['id']}", data={"title": "Learn guitar", "progress": "5", "milestones": "One"})
        self.assertEqual(self.records("goals")[0]["progress"], 5)
        self.assertIn("tick one to count progress", self.client.get("/page/goals").get_data(as_text=True))

    def test_milestones_are_private_and_checked(self):
        goal = self.goal(milestones="One")
        self.assertEqual(self.other.post(f"/goals/{goal['id']}/milestones", data={"number": 0}).status_code, 404)
        for number in ("1", "-1", "x", ""):
            self.tick_milestone(goal, number, status=400)
        self.tick_milestone(goal, 0)
        stale = self.client.post(f"/goals/{goal['id']}/milestones", data={"number": 0, "_expected": json.dumps(goal)})
        self.assertEqual(stale.status_code, 409)

    # ---- dashboard order -----------------------------------------------
    def test_dashboard_sections_follow_the_chosen_order(self):
        self.client.post("/dashboard-widgets", data={"widgets": ["spending", "habits", "spending", "progress"]})
        page = self.client.get("/").get_data(as_text=True)
        self.assertLess(page.index("Recent spending"), page.index("Habit check-in"))
        self.assertEqual(page.count("<h3>Recent spending"), 1)
        self.assertNotIn("<h3>Quick actions", page)
        self.assertIn("Daily progress", page)
        settings = self.client.get("/page/settings").get_data(as_text=True)
        self.assertLess(settings.index('value="spending" checked'), settings.index('value="habits" checked'))
        self.assertLess(settings.index('value="habits" checked'), settings.index('value="deadlines" '))

    # ---- quiet reminders -----------------------------------------------
    def reminder(self, repeat="daily", category="Habit"):
        when = (datetime.now() + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M")
        response = self.client.post("/api/v1/planner/reminders", json={
            "title": category, "category": category, "when": when, "zone": "UTC", "repeat": repeat})
        self.assertEqual(response.status_code, 200, response.data)

    def notices(self):
        with project.app.app_context(), acting_as(self.user_id):
            table = project.db.metadata.tables["planner_reminders"]
            project.db.session.execute(table.update().where(table.c.user_id == self.user_id)
                                       .values(next_at=datetime(2020, 1, 1), enabled=True))
            project.db.session.commit()
        self.tick()
        return len(self.client.get("/api/v1/planner").json["notices"])

    def test_habit_reminders_stop_once_every_habit_is_done(self):
        self.reminder()
        done = lambda: self.client.get("/api/v1/planner").json["reminders"][0]["done_today"]
        self.assertFalse(done())  # No habits yet, so nothing is finished.
        first, second = self.add("habits", name="Read"), self.add("habits", name="Walk")
        self.client.post(f"/check/{first}")
        self.assertFalse(done())
        self.assertEqual(self.notices(), 1)
        self.client.post(f"/check/{second}")
        self.assertTrue(done())
        self.assertEqual(self.notices(), 1)

    def test_one_time_reminders_always_arrive(self):
        self.client.post(f"/check/{self.add('habits', name='Read')}")
        self.reminder(repeat="once")
        self.assertFalse(self.client.get("/api/v1/planner").json["reminders"][0]["done_today"])
        self.assertEqual(self.notices(), 1)


if __name__ == "__main__":
    unittest.main()
