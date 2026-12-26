"""Two devices changing the same account's records."""
import unittest

import support
from ownership import acting_as
from support import project


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.user_id, email = support.create_user()
        self.phone, self.laptop = support.login(email), support.login(email)
        self.count = 0

    def send(self, device, path, status=200, **body):
        self.count += 1
        response = device.post("/api/v1/" + path, json={"operation_id": f"op-{self.count}", **body})
        self.assertEqual(response.status_code, status, response.data)
        return response.json

    def task(self, **values):
        return self.send(self.phone, "records/tasks", values={"title": "Essay", **values})["record"]

    def edit(self, device, before, status=200, expected=None, **values):
        extra = {name: values.pop(name) for name in ("reviewed", "merge") if name in values}
        return self.send(device, f"records/tasks/{before['id']}", status, expected=expected or before,
                         **{"merge": True, **extra}, values={**before, **values})

    def test_edits_to_different_fields_are_combined(self):
        before = self.task()
        self.edit(self.laptop, before, due="2030-01-02")
        record = self.edit(self.phone, before, title="Final essay")["record"]
        self.assertEqual((record["title"], record["due"]), ("Final essay", "2030-01-02"))
        self.assertEqual(self.laptop.get("/api/v1/records/tasks").json, [record])

    def test_edits_to_the_same_field_wait_for_a_choice(self):
        before = self.task()
        laptop = self.edit(self.laptop, before, title="Laptop title", due="2030-01-02")["record"]
        refused = self.edit(self.phone, before, 409, title="Phone title")
        self.assertEqual((refused["fields"], refused["current"]), (["title"], laptop))
        self.assertEqual(self.phone.get("/api/v1/records/tasks").json, [laptop])
        record = self.edit(self.phone, before, title="Phone title", reviewed=laptop)["record"]
        self.assertEqual((record["title"], record["due"]), ("Phone title", "2030-01-02"))

    def test_a_choice_only_covers_the_version_that_was_shown(self):
        before = self.task()
        seen = self.edit(self.laptop, before, title="First")["record"]
        self.edit(self.laptop, seen, title="Second")
        refused = self.edit(self.phone, before, 409, title="Phone", reviewed=seen)
        self.assertEqual(refused["current"]["title"], "Second")

    def test_same_edit_on_both_devices_is_not_a_conflict(self):
        before = self.task()
        self.edit(self.laptop, before, title="Same")
        self.assertEqual(self.edit(self.phone, before, title="Same")["record"]["title"], "Same")

    def test_combined_values_are_still_checked(self):
        before = self.send(self.phone, "records/goals", values={"title": "Run", "start": "2030-01-01",
                                                                "target": "2030-03-01"})["record"]
        path = f"records/goals/{before['id']}"
        self.send(self.laptop, path, expected=before, merge=True, values={**before, "target": "2030-01-10"})
        refused = self.send(self.phone, path, 400, expected=before, merge=True, values={**before, "start": "2030-02-01"})
        self.assertIn("Target date", refused["error"])

    def test_money_is_compared_by_value(self):
        before = self.send(self.phone, "records/expenses", values={"title": "Lunch", "amount": "12.50"})["record"]
        path = f"records/expenses/{before['id']}"
        self.send(self.laptop, path, expected=before, merge=True, values={**before, "amount": "20"})
        record = self.send(self.phone, path, expected=before, merge=True,
                           values={**before, "amount": "12.5", "title": "Dinner"})["record"]
        self.assertEqual((record["title"], record["amount"]), ("Dinner", 20.0))

    def test_an_edit_never_lands_on_another_record_with_the_same_id(self):
        before = self.task()
        self.send(self.laptop, f"records/tasks/{before['id']}", expected=before, delete=True)
        with project.app.app_context(), acting_as(self.user_id):
            project.db.session.add(project.TABLES["tasks"](id=before["id"], title="Another task"))
            project.db.session.commit()
        self.edit(self.phone, before, 409, due="2030-01-02")
        self.assertIsNone(self.phone.get("/api/v1/records/tasks").json[0]["due"])

    def test_deleted_elsewhere_and_edited_here(self):
        before = self.task()
        self.send(self.laptop, f"records/tasks/{before['id']}", expected=before, delete=True)
        self.edit(self.phone, before, 404, title="Kept")

    def test_a_delete_never_removes_a_newer_version(self):
        before = self.task()
        self.edit(self.laptop, before, title="Newer")
        self.send(self.phone, f"records/tasks/{before['id']}", 409, expected=before, delete=True, merge=True)
        self.assertEqual(len(self.phone.get("/api/v1/records/tasks").json), 1)

    def test_older_clients_are_still_refused(self):
        before = self.task()
        self.edit(self.laptop, before, due="2030-01-02")
        self.edit(self.phone, before, 409, title="Old app", merge=False)

    def test_refusals_carry_the_current_state(self):
        habit = self.send(self.phone, "records/habits", values={"name": "Read"})["id"]
        day = {"habit_id": habit, "day": "2030-01-01"}
        self.send(self.laptop, "checkins", **day, expected=None, completed=True)
        refused = self.send(self.phone, "checkins", 409, **day, expected=None, completed=False)
        self.assertEqual(refused["current"], {"completed": True})
        # Without `expected` the day is set, however often it is sent.
        for _ in range(2):
            self.assertTrue(self.send(self.phone, "checkins", **day, completed=True)["record"]["completed"])
        settings = self.send(self.phone, "settings", 409, expected={}, values={})
        self.assertEqual(settings["current"]["id"], 1)
        task = self.task()
        self.assertEqual(self.send(self.phone, f"tasks/{task['id']}/complete", 409, expected={"title": "Old"})["current"],
                         {"title": "Essay", "due": None})


if __name__ == "__main__":
    unittest.main()
