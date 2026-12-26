"""Confirming an email address, and the tool that checks real services."""
import re
import smtplib
import unittest
from datetime import timedelta
from unittest import mock

import support
from support import PASSWORD, project
from test_auth import sql, tables

from auth import utcnow
from tools import check_services

MAIL = dict(SMTP_HOST="smtp.invalid", SMTP_FROM="app@example.test", BASE_URL="https://mylife.example")


class Immediate:
    def __init__(self, target, args, daemon):
        self.start = lambda: target(*args)


class FakeServer:
    """Stands in for smtplib.SMTP and records what would have been sent."""
    sent, error = [], None

    def __init__(self, host, port, timeout):
        self.steps = [(host, port)]

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def starttls(self, context):
        self.steps.append("tls")

    def login(self, user, password):
        if FakeServer.error:
            raise FakeServer.error
        self.steps.append((user, password))

    def send_message(self, message):
        FakeServer.sent.append((self.steps, message))


class MailTestCase(unittest.TestCase):
    def setUp(self):
        support.clear_rate_limits()
        FakeServer.sent, FakeServer.error = [], None
        for patch in (mock.patch.dict(project.app.config, MAIL), mock.patch("auth.threading", mock.Mock(Thread=Immediate)),
                      mock.patch("auth.smtplib.SMTP", FakeServer)):
            patch.start()
            self.addCleanup(patch.stop)

    def link(self, number=-1):
        return re.search(r"https://\S+", FakeServer.sent[number][1].get_content()).group()


class ConfirmationTests(MailTestCase):
    def register(self):
        client, email = project.app.test_client(), support.new_email()
        response = client.post("/register", data={
            "email": email, "password": PASSWORD, "confirm": PASSWORD, "_csrf": support.form_token(client, "/register")})
        self.assertEqual(response.status_code, 302)
        return client, email

    def confirm(self, token, client=None, password=PASSWORD):
        client = client or project.app.test_client()
        return client.post("/confirm-email", data={"token": token, "password": password, "_csrf": support.form_token(client, "/confirm-email")})

    def test_a_new_account_waits_until_the_link_is_used(self):
        client, email = self.register()
        steps, message = FakeServer.sent[0]
        self.assertEqual((message["To"], message["From"], steps[1]), (email, "app@example.test", "tls"))
        self.assertTrue(self.link().startswith("https://mylife.example/confirm-email#"))
        for path in ("/", "/page/journal", "/planner"):
            self.assertTrue(client.get(path).headers["Location"].endswith("/confirm-email"), path)
        self.assertEqual(client.get("/api/v1/tasks").status_code, 403)
        self.assertIn(email, client.get("/confirm-email").get_data(as_text=True))
        token = self.link().split("#")[1]
        self.assertNotIn(token, str(sql(tables["email_confirmations"].select())))
        # Another device, not signed in, can open the link.
        done = self.confirm(token)
        self.assertEqual(done.status_code, 200)
        self.assertNotIn("mylife_session=", str(done.headers.getlist("Set-Cookie")))
        self.assertEqual(client.get("/").status_code, 200)
        self.assertEqual(self.confirm(token).status_code, 400)

    def test_a_link_alone_does_not_confirm_an_account(self):
        stranger, email = self.register()
        token = self.link().split("#")[1]
        for reader in (project.app.test_client(), support.login(support.create_user()[1])):
            refused = self.confirm(token, reader, password="not the password")
            self.assertEqual(refused.status_code, 401)
            self.assertIn(token, refused.get_data(as_text=True))
            self.assertEqual(stranger.get("/").status_code, 302)
        # The person who reads the mailbox can still take the address back.
        reader = project.app.test_client()
        reader.post("/forgot-password", data={"email": email, "_csrf": support.form_token(reader)})
        new = "chosen by the real owner"
        reader.post("/reset-password", data={"token": self.link().split("#")[1], "password": new, "confirm": new,
                                             "_csrf": support.form_token(reader, "/reset-password")})
        self.assertIn("/login", stranger.get("/").headers["Location"])
        self.assertEqual(support.login(email, new).get("/").status_code, 200)

    def test_the_browser_that_registered_needs_no_password(self):
        client, _ = self.register()
        self.assertEqual(self.confirm(self.link().split("#")[1], client, password="").status_code, 200)
        self.assertEqual(client.get("/").status_code, 200)

    def test_password_guesses_on_a_link_are_limited(self):
        self.register()
        token = self.link().split("#")[1]
        codes = [self.confirm(token, password="wrong guess").status_code for _ in range(7)]
        self.assertEqual(codes, [401] * 5 + [429] * 2)

    def test_every_other_route_is_closed_while_waiting(self):
        client, _ = self.register()
        csrf = re.search(r'action="/logout"><input type="hidden" name="_csrf" value="(\w+)"',
                         client.get("/confirm-email").get_data(as_text=True)).group(1)
        from auth import OPEN_ENDPOINTS, PUBLIC_ENDPOINTS, UNCONFIRMED_ENDPOINTS
        from test_auth import SAMPLE_ARGS
        checked = 0
        for rule in project.app.url_map.iter_rules():
            if rule.endpoint in OPEN_ENDPOINTS + PUBLIC_ENDPOINTS + UNCONFIRMED_ENDPOINTS:
                continue
            with project.app.test_request_context():
                path = rule.build({name: SAMPLE_ARGS[name] for name in rule.arguments})[1]
            for method in rule.methods - {"HEAD", "OPTIONS"}:
                response = client.open(path, method=method, headers={"X-CSRF-Token": csrf})
                self.assertIn(response.status_code, (302, 403), (method, path))
                if response.status_code == 403:
                    self.assertTrue(response.json["confirm_email"], (method, path))
                checked += 1
        self.assertGreater(checked, 30)
        self.assertEqual(client.post("/logout", data={"_csrf": csrf}).status_code, 302)

    def test_link_can_be_sent_again_a_few_times_and_expires(self):
        client, _ = self.register()
        first = self.link().split("#")[1]
        codes = [client.post("/confirm-email", data={
            "resend": "1", "_csrf": support.form_token(client, "/confirm-email")}).status_code for _ in range(4)]
        self.assertEqual(codes, [200, 200, 200, 429])
        self.assertEqual(len(FakeServer.sent), 4)
        sql(tables["email_confirmations"].update().values(expires_at=utcnow() - timedelta(seconds=1)))
        self.assertEqual(self.confirm(first).status_code, 400)
        self.assertEqual(client.get("/").status_code, 302)

    def test_forms_need_their_token(self):
        client, _ = self.register()
        for data in ({"resend": "1"}, {"token": self.link().split("#")[1]}):
            self.assertEqual(client.post("/confirm-email", data=data).status_code, 403)
        self.assertEqual(len(FakeServer.sent), 1)

    def test_phone_app_is_told_to_wait(self):
        client = project.app.test_client()
        made = client.post("/api/v1/auth/register", json={"email": support.new_email(), "password": PASSWORD})
        self.assertIs(made.json["confirm_email"], True)
        headers = {"Authorization": "Bearer " + made.json["token"]}
        refused = client.get("/api/v1/tasks", headers=headers)
        self.assertEqual((refused.status_code, refused.json["confirm_email"]), (403, True))
        self.assertEqual(client.post("/api/v1/auth/resend-confirmation", headers=headers).status_code, 200)
        self.confirm(self.link().split("#")[1])
        self.assertIs(client.get("/api/v1/auth/me", headers=headers).json["confirm_email"], False)
        self.assertEqual(client.get("/api/v1/tasks", headers=headers).status_code, 200)

    def test_accounts_registered_without_email_confirm_once_it_works(self):
        _, email = support.create_user()
        self.assertEqual(support.login(email).get("/").status_code, 200)
        with mock.patch.dict(project.app.config, SMTP_HOST=""):
            client, _ = self.register()
            self.assertEqual(client.get("/").status_code, 200)
        self.assertEqual(FakeServer.sent, [])
        self.assertEqual(client.get("/").status_code, 302)
        self.assertIn("We will email you a link", client.get("/confirm-email").get_data(as_text=True))
        client.post("/confirm-email", data={"resend": "1", "_csrf": support.form_token(client, "/confirm-email")})
        self.assertEqual(self.confirm(self.link().split("#")[1]).status_code, 200)
        self.assertEqual(client.get("/").status_code, 200)

    def test_turning_email_off_releases_waiting_accounts(self):
        client, _ = self.register()
        with mock.patch.dict(project.app.config, SMTP_HOST=""):
            self.assertEqual(client.get("/").status_code, 200)

    def test_a_password_reset_by_email_also_confirms(self):
        _, email = self.register()
        client = project.app.test_client()
        client.post("/forgot-password", data={"email": email, "_csrf": support.form_token(client)})
        new = "another long passphrase"
        client.post("/reset-password", data={"token": self.link().split("#")[1], "password": new, "confirm": new,
                                             "_csrf": support.form_token(client, "/reset-password")})
        self.assertEqual(support.login(email, new).get("/").status_code, 200)

    def test_a_mail_failure_keeps_the_account_and_hides_details(self):
        FakeServer.error = smtplib.SMTPAuthenticationError(535, b"private detail")
        with mock.patch.dict(project.app.config, SMTP_USER="u", SMTP_PASSWORD="very-secret"), \
                self.assertLogs(project.app.logger, "ERROR") as logs:
            client, email = self.register()
        self.assertNotRegex(str(logs.output), "private detail|very-secret|" + re.escape(email))
        self.assertEqual(client.get("/confirm-email").status_code, 200)


class CheckServicesTests(MailTestCase):
    NEON = "postgresql://owner:pw@ep-cool-1-pooler.eu.aws.neon.tech/neondb?sslmode=require"

    def test_reads_what_neon_copies(self):
        direct = self.NEON.replace("-pooler", "")
        for text in (self.NEON, f"psql '{self.NEON}'", f'psql "{self.NEON}"', f"  {self.NEON}\n", direct,
                     f"DATABASE_URL='{self.NEON}'", f"\ufeff{self.NEON}\u200b"):
            self.assertEqual(check_services.clean_url(text), direct)

    def test_explains_a_wrong_paste_without_repeating_it(self):
        for text in ("https://console.neon.tech/", self.NEON.replace(":pw@", ":********@"),
                     self.NEON.replace(":pw@", "@"), self.NEON.replace("?sslmode=require", "")):
            with self.assertRaises(check_services.CheckFailed) as caught:
                check_services.clean_url(text)
            self.assertNotIn("neon.tech", str(caught.exception))

    def test_says_what_arrived_when_a_paste_failed(self):
        for text, hint in (("\x16", "did not arrive"), ("npg_abc", "only the password"), ("x" * 40, "40 characters")):
            with self.assertRaisesRegex(check_services.BadPaste, hint):
                check_services.clean_url(text)

    def test_asks_again_after_a_bad_paste(self):
        secrets_typed = iter(["nonsense", self.NEON, "too short", "a" * 16])
        addresses = iter(["me@example.test", "me@example.test"])
        with mock.patch("tools.check_services.getpass.getpass", lambda _: next(secrets_typed)), \
                mock.patch("builtins.input", lambda _: next(addresses)), \
                mock.patch("tools.check_services.check_database", return_value=(17, 0)) as database, \
                mock.patch("builtins.print") as shown:
            self.assertEqual(check_services.main(), 0)
        database.assert_called_once_with(self.NEON.replace("-pooler", ""))
        self.assertEqual(len(FakeServer.sent), 1)
        self.assertIn("Database: OK   Email: OK", str(shown.mock_calls))
        self.assertNotRegex(str(shown.mock_calls), "nonsense|neon.tech|too short|a{16}")

    def test_the_last_lines_say_what_failed(self):
        with mock.patch("tools.check_services.getpass.getpass", return_value=self.NEON), \
                mock.patch("builtins.input", return_value=""), mock.patch("builtins.print") as shown, \
                mock.patch("tools.check_services.check_database", side_effect=check_services.CheckFailed("Refused.")):
            self.assertEqual(check_services.main(), 1)
        self.assertIn("Database: PROBLEM, see above   Email: not checked", str(shown.mock_calls))

    @unittest.skipUnless(support.os.name == "nt", "needs Windows")
    def test_ctrl_v_reads_the_clipboard_on_windows(self):
        support.os.system("echo postgresql://example| clip")
        with mock.patch("tools.check_services.getpass.getpass", return_value="\x16"):
            self.assertEqual(check_services.ask_secret(""), "postgresql://example")

    def test_sends_one_test_email_and_explains_refusal(self):
        check_services.check_mail("me@example.test", "abcd efgh ijkl mnop")
        steps, message = FakeServer.sent[0]
        self.assertEqual(steps, [("smtp.gmail.com", 587), "tls", ("me@example.test", "abcdefghijklmnop")])
        self.assertEqual(message["To"], "me@example.test")
        FakeServer.error = smtplib.SMTPAuthenticationError(535, b"private detail")
        with self.assertRaisesRegex(check_services.CheckFailed, r"refused the sign-in \(code 535\)") as caught:
            check_services.check_mail("me@example.test", "a" * 16)
        self.assertNotIn("private", str(caught.exception))

    def test_a_bad_paste_is_not_blamed_on_the_network(self):
        check_services.check_mail("me@example.test", "abcd\u00a0efgh\u200b ijkl\u2069 mnop\x16")
        self.assertEqual(FakeServer.sent.pop()[0][2][1], "abcdefghijklmnop")
        for wrong in ("", "\u2022" * 16, "abcd efgh ijkl mno", "normal-Password1"):
            with self.assertRaisesRegex(check_services.CheckFailed, "exactly 16 letters"):
                check_services.check_mail("me@example.test", wrong)
        with self.assertRaisesRegex(check_services.CheckFailed, "complete email address"):
            check_services.check_mail("me", "a" * 16)
        self.assertEqual(FakeServer.sent, [])

    def test_a_blocked_port_is_reported_only_when_both_are_blocked(self):
        blocked = mock.Mock(side_effect=TimeoutError("timed out"))
        with mock.patch("auth.smtplib.SMTP", blocked), \
                mock.patch("auth.smtplib.SMTP_SSL", lambda host, port, timeout, context: FakeServer(host, port, timeout)):
            self.assertEqual(check_services.check_mail("me@example.test", "a" * 16), 465)
        self.assertEqual(FakeServer.sent[0][0], [("smtp.gmail.com", 465), ("me@example.test", "a" * 16)])
        with mock.patch("auth.smtplib.SMTP", blocked), mock.patch("auth.smtplib.SMTP_SSL", blocked), \
                self.assertRaisesRegex(check_services.CheckFailed, "port 587: TimeoutError, port 465: TimeoutError"):
            check_services.check_mail("me@example.test", "a" * 16)

    def test_an_untrusted_connection_is_named(self):
        with mock.patch("auth.smtplib.SMTP", mock.Mock(side_effect=check_services.ssl.SSLCertVerificationError())), \
                self.assertRaisesRegex(check_services.CheckFailed, "could not be trusted"):
            check_services.check_mail("me@example.test", "a" * 16)

    @unittest.skipIf(support.USES_SQLITE, "needs PostgreSQL")
    def test_trial_runs_the_app_and_leaves_nothing_behind(self):
        url = check_services.clean_url(support.os.environ["MYLIFE_TEST_DATABASE_URL"])
        before = sql(tables["users"].select())
        version, used = check_services.check_database(url)
        self.assertGreaterEqual(version, 14)
        self.assertGreater(used, 0)
        self.assertEqual(sql(tables["users"].select()), before)
        with project.app.app_context(), project.db.engine.connect() as connection:
            left = connection.execute(project.db.text(
                "SELECT count(*) FROM information_schema.schemata WHERE schema_name LIKE 'mylife_check_%'")).scalar()
        self.assertEqual(left, 0)


if __name__ == "__main__":
    unittest.main()
