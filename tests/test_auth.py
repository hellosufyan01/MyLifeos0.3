"""Registration, sign-in, sessions, CSRF, rate limits, cookies and password reset."""
import hashlib
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest import mock

import support
from support import PASSWORD, project

from auth import safe_next, utcnow

tables = project.db.metadata.tables
SAMPLE_ARGS = {"ident": 1, "key": "tasks", "section": "habits", "kind": "water", "action": "apply", "filename": "style.css"}
PUBLIC = {"static", "service_worker", "health", "ready", "privacy", "terms", "login", "register", "forgot_password",
          "reset_password", "confirm_email", "api_login", "api_register"}


def sql(statement):
    with project.app.app_context(), project.db.engine.begin() as connection:
        result = connection.execute(statement)
        return result.mappings().all() if result.returns_rows else result.rowcount


def sessions_of(user_id):
    table = tables["auth_sessions"]
    return sql(table.select().where(table.c.user_id == user_id))


def age_sessions(user_id, **ages):
    table = tables["auth_sessions"]
    values = {name: utcnow() - age for name, age in ages.items()}
    sql(table.update().where(table.c.user_id == user_id).values(**values))


def cookie_value(client, name="mylife_session"):
    cookie = client.get_cookie(name)
    return cookie.value if cookie else None


class AuthTestCase(unittest.TestCase):
    def setUp(self):
        support.clear_rate_limits()
        self.user_id, self.email = support.create_user()
        self.anonymous = project.app.test_client()

    def post_form(self, client, path, **data):
        data["_csrf"] = support.form_token(client, path)
        return client.post(path, data=data)

    def mobile(self, email=None, password=PASSWORD):
        client = project.app.test_client()
        response = client.post("/api/v1/auth/login", json={"email": email or self.email, "password": password})
        self.assertEqual(response.status_code, 200, response.json)
        return client, {"Authorization": "Bearer " + response.json["token"]}


class RegistrationTests(AuthTestCase):
    def test_register_signs_in_and_hashes_password(self):
        email = support.new_email("new")
        response = self.post_form(self.anonymous, "/register", email="  " + email.upper(),
                                  password=PASSWORD, confirm=PASSWORD)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.anonymous.get("/").status_code, 200)
        users = tables["users"]
        row = sql(users.select().where(users.c.email == email))[0]
        self.assertTrue(row["password_hash"].startswith("scrypt:"))
        self.assertNotIn(PASSWORD, row["password_hash"])

    def test_session_token_is_stored_only_as_a_digest(self):
        client = support.login(self.email)
        token = cookie_value(client)
        stored = sessions_of(self.user_id)[0]["token_hash"]
        self.assertNotEqual(stored, token)
        self.assertEqual(stored, hashlib.sha256(token.encode()).hexdigest())

    def test_rejects_bad_input(self):
        cases = [
            dict(email="not-an-email", password=PASSWORD, confirm=PASSWORD),
            dict(email=support.new_email(), password="short", confirm="short"),
            dict(email=support.new_email(), password="x" * 129, confirm="x" * 129),
            dict(email=support.new_email(), password=PASSWORD, confirm=PASSWORD + "!"),
            dict(email=self.email, password=PASSWORD, confirm=PASSWORD),
        ]
        for case in cases:
            response = self.post_form(project.app.test_client(), "/register", **case)
            self.assertEqual(response.status_code, 400, case["email"])
        for body in (None, [], {"email": 5, "password": PASSWORD}, {"email": support.new_email()}):
            self.assertEqual(self.anonymous.post("/api/v1/auth/register", json=body).status_code, 400, body)

    def test_registration_can_be_turned_off(self):
        with mock.patch.dict(project.app.config, ALLOW_REGISTRATION=False):
            self.assertEqual(self.anonymous.get("/register").status_code, 403)
            response = self.anonymous.post("/api/v1/auth/register",
                                           json={"email": support.new_email(), "password": PASSWORD})
            self.assertEqual(response.status_code, 403)

    def test_registration_is_rate_limited(self):
        codes = [self.anonymous.post("/api/v1/auth/register", json={"email": "bad", "password": "x"}).status_code
                 for _ in range(11)]
        self.assertEqual(codes, [400] * 10 + [429])


class LoginTests(AuthTestCase):
    def test_wrong_password_and_unknown_email_look_the_same(self):
        wrong = self.anonymous.post("/api/v1/auth/login", json={"email": self.email, "password": "wrong password!"})
        unknown = self.anonymous.post("/api/v1/auth/login",
                                      json={"email": support.new_email(), "password": PASSWORD})
        self.assertEqual((wrong.status_code, unknown.status_code), (401, 401))
        self.assertEqual(wrong.json, unknown.json)
        response = self.post_form(self.anonymous, "/login", email=self.email, password="wrong password!")
        self.assertEqual(response.status_code, 401)
        self.assertIsNone(cookie_value(self.anonymous))

    def test_malformed_credentials_are_refused(self):
        for body in (None, [], {}, {"email": ["a"], "password": {"a": 1}}, {"email": self.email, "password": 12}):
            support.clear_rate_limits()
            self.assertEqual(self.anonymous.post("/api/v1/auth/login", json=body).status_code, 401, body)

    def test_repeated_failures_are_blocked(self):
        attempt = {"email": self.email, "password": "wrong password!"}
        codes = [self.anonymous.post("/api/v1/auth/login", json=attempt).status_code for _ in range(5)]
        self.assertEqual(codes, [401] * 5)
        blocked = self.anonymous.post("/api/v1/auth/login", json={"email": self.email, "password": PASSWORD})
        self.assertEqual(blocked.status_code, 429)

    def test_a_parallel_burst_cannot_beat_the_limit(self):
        attempt = {"email": self.email, "password": "wrong password!"}
        send = lambda _: project.app.test_client().post("/api/v1/auth/login", json=attempt).status_code
        with ThreadPoolExecutor(max_workers=8) as pool:
            codes = list(pool.map(send, range(16)))
        self.assertEqual(sorted(codes), [401] * 5 + [429] * 11)

    def test_successful_sign_ins_do_not_use_up_the_shared_limit(self):
        good = {"email": self.email, "password": PASSWORD}
        codes = {self.anonymous.post("/api/v1/auth/login", json=good).status_code for _ in range(35)}
        self.assertEqual(codes, {200})

    def test_redirect_target_stays_on_this_site(self):
        self.assertEqual(safe_next("/page/tasks?q=a"), "/page/tasks?q=a")
        for target in ("https://evil.example", "//evil.example", "/\\evil.example", "javascript:alert(1)",
                       "/\t/evil.example", "", None):
            self.assertEqual(safe_next(target), "/", repr(target))
        client = project.app.test_client()
        token = support.form_token(client)
        response = client.post("/login?next=//evil.example",
                               data={"email": self.email, "password": PASSWORD, "_csrf": token})
        self.assertEqual(response.headers["Location"], "/")


class SwitchingAccountTests(AuthTestCase):
    def test_a_sign_in_form_always_replaces_an_older_session(self):
        for path in ("/login", "/register"):
            support.clear_rate_limits()
            browser = support.login(self.email)
            old = cookie_value(browser)
            table = tables["auth_sessions"]
            sql(table.update().where(table.c.user_id == self.user_id).values(rotated_at=utcnow() - timedelta(days=2)))
            other = support.new_email()
            if path == "/login":
                support.create_user(other)
            token = support.form_token(browser, "/reset-password")
            response = browser.post(path, data={"email": other, "password": PASSWORD, "confirm": PASSWORD, "_csrf": token})
            self.assertEqual(response.status_code, 302)
            page = browser.get("/page/settings").get_data(as_text=True)
            self.assertIn(other, page)
            self.assertNotIn(self.email, page)
            digest = hashlib.sha256(old.encode()).hexdigest()
            self.assertEqual(sql(table.select().where(table.c.token_hash == digest)), [])
            self.assertEqual(sql(table.select().where(table.c.user_id == self.user_id)), [])

    def test_text_that_cannot_be_stored_is_refused(self):
        for email, password in (("\ud800@example.test", PASSWORD), (self.email, "\ud800" * 12), ("a\0b@example.test", PASSWORD)):
            for path, expected in (("login", 401), ("register", 400)):
                support.clear_rate_limits()
                response = self.anonymous.post("/api/v1/auth/" + path, json={"email": email, "password": password})
                self.assertEqual(response.status_code, expected, (path, response.json))


class ProtectionTests(AuthTestCase):
    def test_every_route_refuses_anonymous_requests(self):
        checked = 0
        for rule in project.app.url_map.iter_rules():
            if rule.endpoint in PUBLIC:
                continue
            with project.app.test_request_context():
                path = rule.build({name: SAMPLE_ARGS[name] for name in rule.arguments})[1]
            for method in rule.methods - {"HEAD", "OPTIONS"}:
                response = self.anonymous.open(path, method=method)
                checked += 1
                if response.status_code == 302:
                    self.assertIn("/login", response.headers["Location"], (method, path))
                else:
                    self.assertEqual(response.status_code, 401, (method, path))
        self.assertGreater(checked, 30)

    def test_invalid_tokens_and_cross_use_are_refused(self):
        self.assertEqual(self.anonymous.get("/api/v1/tasks", headers={"Authorization": "Bearer nope"}).status_code, 401)
        client, headers = self.mobile()
        self.assertEqual(client.get("/api/v1/tasks", headers=headers).status_code, 200)
        self.assertIsNone(cookie_value(client))
        # An app token does not open web pages or data downloads.
        self.assertEqual(client.get("/export", headers=headers).status_code, 401)
        # An app token is not accepted as a browser cookie, or the reverse.
        client.set_cookie("mylife_session", headers["Authorization"][7:])
        self.assertEqual(client.get("/api/v1/tasks").status_code, 401)
        web = support.login(self.email)
        bearer = {"Authorization": "Bearer " + cookie_value(web)}
        self.assertEqual(project.app.test_client().get("/api/v1/tasks", headers=bearer).status_code, 401)

    def test_cookie_requests_need_the_csrf_token(self):
        client = support.login(self.email)
        other_id, other_email = support.create_user()
        foreign = support.login(other_email).environ_base["HTTP_X_CSRF_TOKEN"]
        token = client.environ_base.pop("HTTP_X_CSRF_TOKEN")
        attempts = [("/record/tasks", {"data": {"title": "x"}}), ("/api/v1/tasks", {"json": {"title": "x"}}),
                    ("/api/v1/planner/water", {"json": {"ml": 1}}), ("/preferences", {"data": {"name": "x"}}),
                    ("/restore", {}), ("/logout", {}), ("/delete/tasks/1", {})]
        for path, body in attempts:
            self.assertEqual(client.post(path, **body).status_code, 403, path)
            for wrong in ("0" * 64, foreign):
                self.assertEqual(client.post(path, headers={"X-CSRF-Token": wrong}, **body).status_code, 403, path)
        self.assertEqual(client.post("/api/v1/tasks", json={"title": "ok"},
                                     headers={"X-CSRF-Token": token}).status_code, 201)
        self.assertEqual(client.post("/record/tasks", data={"title": "ok", "_csrf": token}).status_code, 200)

    def test_signed_out_forms_need_their_token(self):
        for path in ("/login", "/register", "/forgot-password", "/reset-password"):
            response = self.anonymous.post(path, data={"email": self.email, "password": PASSWORD})
            self.assertEqual(response.status_code, 403, path)

    def test_security_headers_and_cookie_flags(self):
        client = project.app.test_client()
        token = support.form_token(client)
        response = client.post("/login", data={"email": self.email, "password": PASSWORD, "_csrf": token})
        cookie = next(c for c in response.headers.getlist("Set-Cookie") if c.startswith("mylife_session="))
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)
        self.assertNotIn("Secure", cookie)
        page = client.get("/")
        self.assertEqual(page.headers["Cache-Control"], "no-store")
        self.assertEqual(page.headers["X-Frame-Options"], "DENY")

    def test_production_cookies_are_secure_and_host_bound(self):
        with mock.patch.dict(project.app.config, SECURE_COOKIES=True):
            client = project.app.test_client()
            base = "https://localhost"
            page = client.get("/login", base_url=base).get_data(as_text=True)
            token = page.split('name="_csrf" value="')[1].split('"')[0]
            response = client.post("/login", base_url=base,
                                   data={"email": self.email, "password": PASSWORD, "_csrf": token})
            cookie = next(c for c in response.headers.getlist("Set-Cookie") if c.startswith("__Host-mylife_session="))
            for flag in ("Secure", "HttpOnly", "SameSite=Lax", "Path=/"):
                self.assertIn(flag, cookie)
            self.assertNotIn("Domain=", cookie)
            self.assertIn("max-age", response.headers["Strict-Transport-Security"])


class SessionTests(AuthTestCase):
    def test_idle_session_expires(self):
        client = support.login(self.email)
        age_sessions(self.user_id, last_seen=timedelta(days=8))
        self.assertEqual(client.get("/api/v1/tasks").status_code, 401)
        self.assertEqual(sessions_of(self.user_id), [])

    def test_absolute_expiry_applies_to_active_sessions(self):
        client = support.login(self.email)
        _, headers = self.mobile()
        age_sessions(self.user_id, expires_at=timedelta(seconds=1))
        self.assertEqual(client.get("/api/v1/tasks").status_code, 401)
        self.assertEqual(self.anonymous.get("/api/v1/tasks", headers=headers).status_code, 401)

    def test_background_polling_does_not_extend_a_session(self):
        client = support.login(self.email)
        age_sessions(self.user_id, last_seen=timedelta(days=2))
        before = sessions_of(self.user_id)[0]["last_seen"]
        self.assertEqual(client.get("/api/v1/revision", headers={"X-Background": "1"}).status_code, 200)
        self.assertEqual(sessions_of(self.user_id)[0]["last_seen"], before)
        client.get("/api/v1/revision")
        self.assertGreater(sessions_of(self.user_id)[0]["last_seen"], before)

    def test_web_token_is_rotated_with_a_short_grace_period(self):
        client = support.login(self.email)
        old = cookie_value(client)
        age_sessions(self.user_id, rotated_at=timedelta(hours=25))
        self.assertEqual(client.get("/api/v1/tasks").status_code, 200)
        self.assertNotEqual(cookie_value(client), old)
        stale = project.app.test_client()
        stale.set_cookie("mylife_session", old)
        self.assertEqual(stale.get("/api/v1/tasks").status_code, 200)
        age_sessions(self.user_id, rotated_at=timedelta(minutes=2))
        self.assertEqual(stale.get("/api/v1/tasks").status_code, 401)
        self.assertEqual(client.get("/api/v1/tasks").status_code, 200)

    def test_sign_in_replaces_the_previous_session(self):
        client = support.login(self.email)
        old = cookie_value(client)
        response = client.get("/login")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(sessions_of(self.user_id)), 1)
        self.assertEqual(cookie_value(client), old)

    def test_logout_revokes_a_copied_cookie(self):
        client = support.login(self.email)
        copy = project.app.test_client()
        copy.set_cookie("mylife_session", cookie_value(client))
        self.assertEqual(client.post("/logout").status_code, 302)
        self.assertEqual(client.get("/").status_code, 302)
        self.assertEqual(copy.get("/api/v1/tasks").status_code, 401)

    def test_logout_everywhere(self):
        first, second = support.login(self.email), support.login(self.email)
        _, headers = self.mobile()
        self.assertEqual(first.post("/logout", data={"everywhere": "1"}).status_code, 302)
        self.assertEqual(second.get("/api/v1/tasks").status_code, 401)
        self.assertEqual(self.anonymous.get("/api/v1/tasks", headers=headers).status_code, 401)

    def test_a_replaced_app_token_cannot_be_refreshed(self):
        client, headers = self.mobile()
        renewed = client.post("/api/v1/auth/refresh", json={}, headers=headers).json["token"]
        self.assertEqual(client.post("/api/v1/auth/refresh", json={}, headers=headers).status_code, 409)
        fresh = {"Authorization": "Bearer " + renewed}
        self.assertEqual(client.get("/api/v1/tasks", headers=fresh).status_code, 200)

    def test_mobile_refresh_and_logout(self):
        client, headers = self.mobile()
        expires = client.get("/api/v1/auth/me", headers=headers).json["expires_at"]
        renewed = client.post("/api/v1/auth/refresh", json={}, headers=headers).json
        self.assertEqual(renewed["expires_at"], expires)
        fresh = {"Authorization": "Bearer " + renewed["token"]}
        age_sessions(self.user_id, rotated_at=timedelta(minutes=2))
        self.assertEqual(client.get("/api/v1/tasks", headers=headers).status_code, 401)
        self.assertEqual(client.get("/api/v1/tasks", headers=fresh).status_code, 200)
        self.assertEqual(client.post("/api/v1/auth/logout", json={}, headers=fresh).status_code, 200)
        self.assertEqual(client.get("/api/v1/tasks", headers=fresh).status_code, 401)


class PasswordChangeTests(AuthTestCase):
    def change(self, client, **body):
        headers = body.pop("headers", None)
        return client.post("/api/v1/auth/password", json=body, headers=headers)

    def test_changing_the_password_signs_out_other_devices(self):
        here, elsewhere = support.login(self.email), support.login(self.email)
        phone, bearer = self.mobile()
        old_cookie = cookie_value(here)
        with project.app.app_context():
            project.app.extensions["auth"]["create_reset_token"](self.user_id)
        new = "a different long password"
        response = self.change(here, current=PASSWORD, password=new, confirm=new)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertNotEqual(cookie_value(here), old_cookie)
        self.assertEqual(here.get("/").status_code, 200)
        self.assertEqual(elsewhere.get("/").status_code, 302)
        self.assertEqual(phone.get("/api/v1/tasks", headers=bearer).status_code, 401)
        copied = project.app.test_client()
        copied.set_cookie("mylife_session", old_cookie)
        self.assertEqual(copied.get("/").status_code, 302)
        resets = tables["password_resets"]
        self.assertEqual(sql(resets.select().where(resets.c.user_id == self.user_id)), [])
        old = self.anonymous.post("/api/v1/auth/login", json={"email": self.email, "password": PASSWORD})
        self.assertEqual(old.status_code, 401)
        self.mobile(password=new)

    def test_app_can_change_the_password_and_stays_signed_in(self):
        phone, bearer = self.mobile()
        response = self.change(phone, current=PASSWORD, password="another long password", headers=bearer)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(phone.get("/api/v1/tasks", headers=bearer).status_code, 401)
        renewed = {"Authorization": "Bearer " + response.json["token"]}
        self.assertEqual(phone.get("/api/v1/tasks", headers=renewed).status_code, 200)

    def test_bad_changes_are_refused(self):
        client = support.login(self.email)
        for body in ({}, {"current": 5, "password": "x" * 12}, {"current": "wrong", "password": "x" * 12},
                     {"current": PASSWORD, "password": "short"}, {"current": PASSWORD, "password": PASSWORD},
                     {"current": PASSWORD, "password": "x" * 12, "confirm": "y" * 12}):
            with self.subTest(body=body):
                support.clear_rate_limits()
                self.assertEqual(self.change(client, **body).status_code, 400)
        self.mobile()

    def test_password_guesses_from_an_open_session_are_limited(self):
        client = support.login(self.email)
        for _ in range(5):
            self.assertEqual(self.change(client, current="wrong", password="x" * 12).status_code, 400)
        self.assertEqual(self.change(client, current=PASSWORD, password="x" * 12).status_code, 429)
        deletion = client.post("/api/v1/auth/delete-account", json={"email": self.email, "current": PASSWORD})
        self.assertEqual(deletion.status_code, 429)

    def test_account_changes_need_the_csrf_token(self):
        client = support.login(self.email)
        del client.environ_base["HTTP_X_CSRF_TOKEN"]
        self.assertEqual(self.change(client, current=PASSWORD, password="x" * 12).status_code, 403)
        self.assertEqual(client.post("/api/v1/auth/delete-account",
                                     data={"email": self.email, "current": PASSWORD}).status_code, 403)

    def test_the_demo_does_not_replace_the_cookie_of_a_personal_copy(self):
        personal = cookie_value(support.login(self.email))
        with mock.patch.dict(project.app.config, DEMO_LOGIN=[self.email, PASSWORD]):
            client = project.app.test_client()
            client.set_cookie("mylife_session", personal)
            self.assertIn(self.email, client.get("/login").get_data(as_text=True))
            self.post_form(client, "/login", email=self.email, password=PASSWORD)
            self.assertEqual(client.get("/").status_code, 200)
        self.assertEqual(cookie_value(client), personal)
        self.assertTrue(cookie_value(client, "mylife_session_demo"))
        self.assertNotIn(self.email, project.app.test_client().get("/login").get_data(as_text=True))


class PasswordResetTests(AuthTestCase):
    NEW = "a brand new passphrase"

    def setUp(self):
        super().setUp()
        self.sent = []
        mail = dict(SMTP_HOST="smtp.invalid", SMTP_FROM="app@example.test", BASE_URL="https://mylife.example")
        config = mock.patch.dict(project.app.config, mail)
        config.start()
        self.addCleanup(config.stop)

        class Immediate:
            def __init__(self, target, args, daemon):
                self.start = lambda: target(*args)

        sender = mock.patch.dict(project.app.extensions,
                                 send_reset_mail=lambda email, link, config: self.sent.append((email, link)))
        sender.start()
        self.addCleanup(sender.stop)
        thread = mock.patch("auth.threading.Thread", Immediate)
        thread.start()
        self.addCleanup(thread.stop)

    def request_link(self, email):
        client = project.app.test_client()
        # Any signed-out page supplies the token, even when this form is hidden.
        token = support.form_token(client, "/login")
        return client.post("/forgot-password", data={"email": email, "_csrf": token})

    def reset(self, token, password=None):
        password = password or self.NEW
        return self.post_form(project.app.test_client(), "/reset-password",
                              token=token, password=password, confirm=password)

    def test_full_flow_is_single_use_and_revokes_sessions(self):
        client = support.login(self.email)
        self.assertEqual(self.request_link(self.email).status_code, 200)
        email, link = self.sent[0]
        self.assertEqual(email, self.email)
        self.assertTrue(link.startswith("https://mylife.example/reset-password#"))
        token = link.split("#")[1]
        resets = tables["password_resets"]
        stored = sql(resets.select().where(resets.c.user_id == self.user_id))[0]["token_hash"]
        self.assertEqual(stored, hashlib.sha256(token.encode()).hexdigest())
        self.assertEqual(self.reset(token, "short").status_code, 400)
        self.assertEqual(self.reset(token).status_code, 200)
        self.assertEqual(self.reset(token, "yet another passphrase").status_code, 400)
        self.assertEqual(client.get("/api/v1/tasks").status_code, 401)
        old = self.anonymous.post("/api/v1/auth/login", json={"email": self.email, "password": PASSWORD})
        self.assertEqual(old.status_code, 401)
        support.login(self.email, self.NEW)

    def test_only_the_newest_unexpired_link_works(self):
        self.request_link(self.email)
        self.request_link(self.email)
        first, second = [link.split("#")[1] for _, link in self.sent]
        self.assertEqual(self.reset(first).status_code, 400)
        resets = tables["password_resets"]
        sql(resets.update().where(resets.c.user_id == self.user_id)
            .values(expires_at=utcnow() - timedelta(seconds=1)))
        self.assertEqual(self.reset(second).status_code, 400)

    def test_unknown_email_gets_the_same_answer_and_requests_are_limited(self):
        known, unknown = self.request_link(self.email), self.request_link(support.new_email())
        self.assertEqual((known.status_code, unknown.status_code), (200, 200))
        strip = lambda r: r.get_data(as_text=True).split("<body>")[1].split('name="_csrf"')[0]
        self.assertEqual(strip(known), strip(unknown))
        self.assertEqual(len(self.sent), 1)
        codes = [self.request_link(self.email).status_code for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])

    def test_link_ignores_the_request_host(self):
        client = project.app.test_client()
        base = "http://attacker.example"
        page = client.get("/forgot-password", base_url=base).get_data(as_text=True)
        token = page.split('name="_csrf" value="')[1].split('"')[0]
        client.post("/forgot-password", base_url=base, data={"email": self.email, "_csrf": token})
        self.assertTrue(self.sent[0][1].startswith("https://mylife.example/"))

    def test_without_email_delivery_no_token_is_created(self):
        with mock.patch.dict(project.app.config, SMTP_HOST=""):
            response = self.request_link(self.email)
        self.assertIn("cannot send email", response.get_data(as_text=True))
        self.assertEqual(self.sent, [])
        resets = tables["password_resets"]
        self.assertEqual(sql(resets.select().where(resets.c.user_id == self.user_id)), [])

    def test_owner_can_create_a_link_from_the_console(self):
        result = project.app.test_cli_runner().invoke(args=["reset-link", self.email])
        self.assertEqual(result.exit_code, 0, result.output)
        token = result.output.strip().split("#")[1]
        self.assertEqual(self.reset(token).status_code, 200)


if __name__ == "__main__":
    unittest.main()
