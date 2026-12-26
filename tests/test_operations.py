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
