# MyLife OS 0.3

An independent development version of the Flask life-management application. The web interface retains the dashboard and 13 navigation modules. This repository also contains planning tools, a PWA shell and an Android development client.

## Run locally

Use Python 3.11 or later. From this repository's directory on Windows:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe launcher.py
```

The launcher opens the dashboard at http://127.0.0.1:5052. The Windows shortcut script `Start_MyLife_OS.bat` performs the same setup. The default database is `mylife_v03.db` beside the application. Set `MYLIFE_DATABASE` to use a different SQLite path. The optional `DATABASE_URL` selects a SQLAlchemy database URL, including PostgreSQL. The test suite and schema upgrade run against PostgreSQL 17 in CI. Neon itself has not been tested.

## Accounts

Every page and API now needs an account, and each account sees only its own records. **Upgrading an existing install: your old records are hidden until you claim them.** Follow [accounts and upgrading](docs/AUTHENTICATION.md) before first use.

## Web features

- Dashboard, habits, tasks, finances, goals, analytics, fitness, nutrition, study, sleep, mood and journal, daily routine, and settings.
- Dashboard widgets can be shown or hidden in Settings. Daily highlights use recorded activity.
- Planner at `/planner` for water logs, recurring tasks, subtasks, reminders and an in-app notification history.
- Task calendar and completion board at `/calendar`, linked from the planner.
- PWA manifest and service worker for an offline fallback. Pages and records require a connection. Installation behavior varies by browser.
- Backup and restore (an SQLite file), plus JSON export. Each holds only the signed-in account's records. Backups contain personal data.

The local launcher and `python app.py` start a planner worker that runs every 30 seconds while the process is running. The planner also processes due work when its data endpoint is requested or when `flask --app app planner-tick` runs. WSGI hosting needs a separately managed scheduler. Missed reminder intervals are skipped to avoid flooding. Recurring task catch-up is limited to 31 occurrences per tick.

## Mobile preview

The `mobile/` directory contains an Expo Router client for life records, task calendars, planner items, settings and local notification scheduling. It caches records in SQLite and checks for changes when a screen becomes active and every 30 seconds while it is focused. Queued writes use operation identifiers and compare previous record snapshots. Conflicts are shown as pending changes for review and discard. The Android JavaScript bundle has been exported, but no APK or physical-device test has been completed.

```sh
cd mobile
npm install
npm run typecheck
npm start
```

The Android emulator can reach the host at `http://10.0.2.2:5000` if the Flask development server runs on port 5000. For another device, enter the reachable development server address in the app. For a preview APK, Expo documents an internal distribution build using the included `preview` profile. No cloud builds or subscriptions were started.

Expo lists up to 15 Android and 15 iOS builds per month on its free plan, with low-priority queues and a 45-minute build timeout. Free accounts do not incur overage charges. Paid plans can incur usage charges. The requirement for a payment card was not independently confirmed. See [Expo pricing](https://expo.dev/pricing), [billing FAQ](https://docs.expo.dev/billing/faq/) and [APK guidance](https://docs.expo.dev/build-reference/apk/).

## Tests

```sh
python -B -m unittest discover -s tests -v
```

The automated Flask tests use a temporary SQLite database within this repository. Set `MYLIFE_TEST_DATABASE_URL` to an empty throwaway PostgreSQL database to run them there. Mobile account-isolation tests run with `cd mobile && npm test` (Node 22). Browser checks in `tests/browser_check.py` require Playwright and its browser separately. The test suite does not establish Neon, mobile-device or live-host behavior.

## Project status

This is a development preview. Accounts and per-user ownership are implemented and tested, but not independently audited or run on a live host. Verified Neon migration, server push, hosted background scheduling, AI assistance and gamification remain unfinished. Mobile device behavior and production hosting remain unverified. Do not treat this preview as ready for shared public deployment. See [stability notes](docs/STABILITY.md).

No previous repository, live deployment or production database is used by this project. Existing personal records are not included. See [development notes](docs/DEVELOPMENT.md) for architecture and verification scope.
