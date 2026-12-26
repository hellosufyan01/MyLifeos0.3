"""Health, error log, request limits, long lists and policy pages."""
import unittest
from unittest import mock

import operations
import support
from ownership import acting_as
from support import project

app = project.app


class OperationsTests(unittest.TestCase):
    def setUp(self):
        self.user_id, email = support.create_user()
        self.client = support.login(email)
        self.anonymous = app.test_client()

    def test_readiness_follows_the_database(self):
        response = self.anonymous.get("/health/ready")
        self.assertEqual((response.status_code, response.json), (200, {"database": "ok"}))
        with app.app_context():
            engine = project.db.engine
        with mock.patch.object(type(engine), "connect", side_effect=RuntimeError("password=secret")), \
                self.assertLogs(app.logger, "ERROR") as logs:
            response = self.anonymous.get("/health/ready")
        self.assertEqual((response.status_code, response.json), (503, {"database": "unavailable"}))
        self.assertNotIn("secret", str(logs.output))

    def test_a_full_account_can_only_make_room(self):
        sizes = app.extensions["account_size"]
        with app.app_context():
            start = sizes.measure(self.user_id)
        note = {"values": {"title": "Entry", "notes": "x" * 9000, "day": "2026-12-26"}}

        def add(number):
            return self.client.post("/api/v1/records/journal", json=note | {"operation_id": f"size-{number}"})
        first = add(0).json["id"]
        with app.app_context():
            self.assertGreater(sizes.measure(self.user_id), start + 9000)
        # Room for two more entries. Refused ones are measured again, not guessed.
        with mock.patch.object(sizes, "limit", return_value=start + 30000), mock.patch.object(sizes, "RECHECK", -1):
            with self.assertLogs(app.logger, "WARNING"):
                codes = [add(number).status_code for number in range(1, 6)]
            self.assertEqual(codes, [200, 200, 400, 400, 400])
            other = support.login(support.create_user()[1])
            self.assertEqual(other.post("/api/v1/records/journal", json=note | {"operation_id": "o"}).status_code, 200)
            removed = self.client.post(f"/delete/journal/{first}")
            self.assertEqual(removed.status_code, 200)
            self.assertEqual(add(9).status_code, 200)
        rows = {"journal": [{"notes": "x" * 9000}] * 10}
        with mock.patch.object(sizes, "limit", return_value=50000):
            self.assertTrue(sizes.too_large(rows))
        self.assertFalse(sizes.too_large(rows))

    def test_the_number_of_accounts_can_be_limited(self):
        with mock.patch.dict(app.config, MAX_ACCOUNTS=1):
            response = self.anonymous.post("/api/v1/auth/register", json={
                "email": support.new_email(), "password": support.PASSWORD})
        self.assertEqual(response.status_code, 403)

    def test_the_log_shows_how_many_proxies_a_request_passed(self):
        with self.assertLogs(app.logger, "WARNING") as logs:
            for _ in range(2):
                self.anonymous.get("/login", headers={"X-Forwarded-For": "203.0.113.9, 10.0.0.1, 10.0.0.2"})
        self.assertEqual(len(logs.output), 1)
        self.assertIn("through 3 proxies", logs.output[0])
        self.assertNotIn("203.0.113.9", logs.output[0])

    def test_pages_hold_no_script_that_the_browser_would_refuse(self):
        self.client.post("/api/v1/records/habits", json={"values": {"name": "Walk", "category": "Health", "kind": "Positive"},
                                                         "operation_id": "csp"})
        for path in ("/", "/page/habits", "/page/goals?new=1", "/page/analytics", "/page/settings", "/planner", "/calendar",
                     "/reports", "/login", "/register", "/privacy"):
            client = self.anonymous if path in ("/login", "/register", "/privacy") else self.client
            response = client.get(path)
            self.assertIn("script-src 'self';", response.headers["Content-Security-Policy"])
            self.assertNotRegex(response.get_data(as_text=True), r"<[^>]+\son[a-z]+=|<script>", path)

    def broken(self, path):
        with mock.patch.dict(app.config, PROPAGATE_EXCEPTIONS=False, TESTING=False), \
                mock.patch.object(project, "rows", side_effect=ValueError("my private diary")), \
                self.assertLogs(app.logger, "ERROR") as logs:
            return self.client.get(path), "\n".join(logs.output)

    def test_a_failure_gives_a_reference_that_is_in_the_log(self):
        response, log = self.broken("/page/tasks?q=embarrassing")
        self.assertEqual(response.status_code, 500)
        page = response.get_data(as_text=True)
        reference = page.split("reference: <b>")[1][:8]
        self.assertIn(f"ref={reference} GET /page/<section> account={self.user_id}", log)
        self.assertIn("ValueError", log)
        self.assertNotIn("embarrassing", log)
        self.assertNotIn("diary", page)
        response, _ = self.broken("/api/v1/records/tasks")
        self.assertRegex(response.json["error"], "Reference: [0-9a-f]{8}$")

    def test_a_hosted_log_leaves_out_error_messages(self):
        with app.test_request_context("/"), self.assertLogs(app.logger, "ERROR") as logs, \
                mock.patch.dict(app.config, SECURE_COOKIES=True):
            words = "my private diary"
            try:
                raise ValueError(words)
            except ValueError as error:
                app.log_exception((ValueError, error, error.__traceback__))
        self.assertIn("ValueError", logs.output[0])
        self.assertNotIn("diary", logs.output[0])

    def test_database_errors_do_not_show_values(self):
        with app.app_context():
            with self.assertRaises(Exception) as caught:
                with project.db.engine.connect() as connection:
                    connection.execute(project.db.text("SELECT :word FROM missing_table"), {"word": "diary"})
        self.assertNotIn("diary", str(caught.exception))

    def test_unknown_pages_are_explained(self):
        response = self.client.get("/page/nothing")
        self.assertEqual(response.status_code, 404)
        self.assertIn("This page is not available", response.get_data(as_text=True))

    def test_one_account_cannot_flood_the_server(self):
        other = support.login(support.create_user()[1])
        with mock.patch.object(operations, "WRITE_LIMIT", (3, 60)), mock.patch.object(operations, "HEAVY_LIMIT", (1, 3600)):
            codes = [self.client.post("/record/tasks", data={"title": "x"}).status_code for _ in range(5)]
            self.assertEqual(codes, [200, 200, 200, 429, 429])
            self.assertEqual(other.post("/record/tasks", data={"title": "x"}).status_code, 200)
            self.assertEqual([self.client.get("/export").status_code for _ in range(2)], [200, 429])
            self.assertEqual(self.client.get("/").status_code, 200)

    def test_limits_reopen_and_forget_quiet_accounts(self):
        limit = operations.RequestLimit()
        self.assertEqual([limit.reached("a", (2, 60), now) for now in (0, 1, 2, 60.5)], [False, False, True, False])
        for number in range(10001):
            limit.reached(number, (2, 60), 0)
        limit.reached("late", (2, 60), 4000)
        self.assertLess(len(limit.seen), 5)

    def test_long_lists_are_shown_in_steps(self):
        with app.app_context(), acting_as(self.user_id):
            for number in range(150):
                project.db.session.add(project.TABLES["tasks"](title=f"Item {number:03}", category="Home"))
            project.db.session.commit()
        page = self.client.get("/page/tasks?q=item").get_data(as_text=True)
        self.assertEqual(page.count('class="record"'), 100)
        self.assertIn("Showing the newest 100 of 150", page)
        self.assertIn("Item 149", page)
        self.assertIn("/page/tasks?q=item&amp;show=200", page)
        page = self.client.get("/page/tasks?q=item&show=200").get_data(as_text=True)
        self.assertEqual(page.count('class="record"'), 150)
        self.assertNotIn("Show more", page)
        for show in ("-5", "many", "9" * 30):
            self.assertEqual(self.client.get("/page/tasks?show=" + show).status_code, 200)

    def test_policy_pages(self):
        for path in ("/privacy", "/terms"):
            page = self.anonymous.get(path).get_data(as_text=True)
            self.assertIn("<b>Draft.</b>", page)
            with mock.patch.dict(app.config, OPERATOR="Example Ltd", CONTACT="help@example.test", POLICY_DATE="1 March 2030"):
                page = self.anonymous.get(path).get_data(as_text=True)
            self.assertNotIn("Draft", page)
            self.assertIn("help@example.test", page)
            self.assertIn("Example Ltd", page)
        self.assertIn('href="/privacy"', self.anonymous.get("/register").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
