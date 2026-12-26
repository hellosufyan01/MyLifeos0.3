# Accounts, data ownership and upgrading

## Upgrading an existing single-user install

The first start of this version changes the database schema (version 5 to 6). The change is additive: it adds an owner column and new tables, and rewrites no existing rows. Your old records have no owner, so **they are hidden until you claim them**. They are not deleted.

1. Stop the application.
2. Copy `mylife_v03.db` somewhere safe yourself.
3. Start the application. On SQLite it also saves `backups/pre-migration-*.db` before changing anything.
4. Create your account at `/register`.
5. Claim the old records (Windows):

   ```powershell
   .\.venv\Scripts\python.exe -m flask --app app claim-legacy-data you@example.com
   ```

   Elsewhere: `flask --app app claim-legacy-data you@example.com`. SQLite is backed up again first. Only one account can ever claim the old records. The command shows when the account was created and asks you to confirm; if that date is not when you registered, stop.
6. Sign in and check your records.

**Set `DATABASE_URL` with care.** The application upgrades whatever database it is pointed at as soon as it starts. Never start a development checkout against a production database.

### PostgreSQL and Neon

Take a `pg_dump` or create a Neon branch first, and try the upgrade on that copy. Start one instance for the upgrade, then run `claim-legacy-data` with the same `DATABASE_URL`. To move SQLite data into PostgreSQL, see [cloud database and recovery](CLOUD_AND_RECOVERY.md).

### Rolling back

Stop the application, then use the previous code **together with** the pre-migration backup. Records created after the upgrade are not in that backup. Do not run the previous code against an upgraded database: it has no accounts, so it would show every user's records to anyone who can reach it.

## Server commands

| Command | Purpose |
|---|---|
| `flask --app app create-user EMAIL` | Create an account (works when registration is off) |
| `flask --app app reset-link EMAIL` | Print a 30-minute, single-use password reset link |
| `flask --app app claim-legacy-data EMAIL` | Assign pre-account records to one account |
| `flask --app app planner-tick` | Process due reminders and recurring tasks for all accounts |

## Settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `MYLIFE_ENV=production` | unset (`wsgi.py` sets it) | Secure, `__Host-` cookies and HSTS |
| `MYLIFE_SECURE_COOKIES=1` | unset | The same without the production flag |
| `MYLIFE_TRUSTED_PROXIES` | `0` | Number of reverse proxies in front. **Set this behind a proxy**, or all visitors share one rate limit. Never set it without a proxy |
| `MYLIFE_ALLOW_REGISTRATION=0` | on | Turn off self-registration |
| `MYLIFE_MAX_ACCOUNTS` | no limit | Registration stops at this many accounts |
| `MYLIFE_ACCOUNT_MB` | `20` in production, otherwise no limit | Rough storage for each account. A full account can still delete, export and restore |
| `MYLIFE_SESSION_IDLE_MINUTES` | `10080` (7 days) | Sign out after this much inactivity |
| `MYLIFE_SESSION_DAYS` | `30` | Maximum session length |
| `MYLIFE_BASE_URL` | unset | Public `https://` address used in reset links |
| `MYLIFE_SMTP_HOST`, `_PORT`, `_USER`, `_PASSWORD`, `_FROM` | unset, port `587` | Encrypted mail (STARTTLS, or TLS from the start on port `465`) for password reset and email confirmation. Both are off until host, from and base URL are set. See [email](CLOUD_AND_RECOVERY.md#check-the-database-and-email-first) |

No application secret key is needed. Session tokens are random values held in the database as SHA-256 digests.

## How it works

- **Passwords:** Werkzeug scrypt, 10 to 128 characters.
- **Browser sessions:** `HttpOnly`, `SameSite=Lax` cookie. The token is replaced every 24 hours, with a 60-second grace period for requests already in flight. Background polling does not extend a session.
- **App sessions:** bearer token, accepted only under `/api/`, renewable through `/api/v1/auth/refresh` with the current token only. The app keeps it with `expo-secure-store` (Android Keystore, iOS Keychain), and Android backup of app data is turned off. Rebuild the native app after this change.
- **Restore:** files holding more than one account, or generated columns, are refused. The newest 10 safety copies per account are kept.
- **CSRF:** every cookie-authenticated write needs the session's token (`X-CSRF-Token` header or `_csrf` field).
- **Rate limits per 15 minutes:** 5 failed sign-ins per email and address, 30 per address. Per hour: 100 per email, 10 registrations per address, 3 reset emails per account.
- **Email confirmation:** when email is set up, a new account must open an emailed link before it can use anything but sign-out, account deletion and the page that sends the link again. Links last 24 hours, work once, and are stored as digests; a new link can be asked for 4 times an hour. A password reset by email confirms the address too. Confirming also needs the account's password, or a browser already signed in to that account, so a link alone is not enough. Accounts registered while email was off are asked to confirm once it is on. Accounts from before schema version 7, and those made with `create-user`, are not (that version adds one column, `users.awaiting_email`, and one table). Turning email off releases everyone who is waiting. If someone cannot receive the email, use `reset-link`.
- **Password change** (Settings, or the app's Account screen) asks for the current password, signs out every other device, gives this one a new session and cancels open reset links.
- **Account deletion** asks for the email and password, then removes the account, its records, sessions and restore safety copies in one step. Whole-database copies made during an upgrade (`backups/pre-migration-*`, `pre-claim-*`) are not changed; the server owner must delete those. Whole-database backups keep the account until they are rotated out, and importing one brings it back.
- **Demo:** the demo launcher sets `MYLIFE_DEMO_LOGIN`, which fills in the sign-in page and uses separate cookie names. Never set it on a real server.
- **Ownership:** every private table has `user_id`. Routes filter with `owned()` and `find()` from `ownership.py`; a session guard filters ORM queries again and raises if no user is set. Another user's record id returns 404.

### Adding a new private table

Inherit `Owned`, query through `owned()` or `find()`, and add the table to `transfer.py` so backups include it. A test fails if a new table is neither owned nor listed as shared.

### Shared tables

`users`, `auth_sessions`, `password_resets`, `email_confirmations`, `auth_attempts`, `schema_version` and `legacy_claim` are account or system tables. `preference`, `planner_mobile_operations` and `change_version` are the pre-account tables, kept so nothing is lost; no page or API reads them.

## Known limitations

- No multi-factor authentication. An account that is never confirmed stays until its owner deletes it.
- Registration reveals whether an email already has an account. Someone who knows an email can trigger its hourly sign-in or reset limit.
- Isolation is enforced by the application. There is no database row-level security, and `user_id` stays nullable for unclaimed legacy rows.
- The content security policy allows scripts only from this site, but does not restrict styles. HTML must hold no inline script or `on...` attributes.
- The phone app encrypts cached records and queued changes with a key kept in the platform secure store. The website keeps only unsent changes, unencrypted, in the browser until they are sent, discarded or the person signs out. Revoking a session or "sign out on all devices" does not erase either from another device.
- `npm audit` reports advisories in Expo SDK 54 dependencies that predate accounts. Fixing all of them needs an SDK upgrade.
- Server-side backup copies are unencrypted, and migration and claim copies are never pruned. Restore needs a writable disk, so it will not work on read-only serverless hosts.
- Restoring a backup discards stored operation ids, so an app change that was mid-retry can be applied twice.

