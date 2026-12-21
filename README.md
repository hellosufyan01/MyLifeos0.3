# MyLife OS 0.3

An independent development version of the Flask life-management application. The web interface retains the existing dashboard and 13 navigation modules. This repository also contains a planning extension, a PWA shell and an early Android client.

## Run locally

Use Python 3.11 or later. From this repository's directory on Windows:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe launcher.py
```

The launcher opens the dashboard at http://127.0.0.1:5052. The Windows shortcut script `Start_MyLife_OS.bat` performs the same setup. The default database is `mylife_v03.db` beside the application. Set `MYLIFE_DATABASE` to use a different SQLite path. The optional `DATABASE_URL` selects a SQLAlchemy database URL, including PostgreSQL. PostgreSQL operation and migration have not been verified.

## Web features

- Dashboard, habits, tasks, finances, goals, analytics, fitness, nutrition, study, sleep, mood and journal, daily routine, and settings.
- Dashboard widgets can be shown or hidden in Settings. Daily highlights use recorded activity.
- Planner at `/planner` for water logs, recurring tasks, subtasks, reminders and an in-app notification history.
- Task calendar and completion board at `/calendar`, linked from the planner.
- PWA manifest and service worker for an offline fallback. Pages and records require a connection. Installation behavior varies by browser.
- SQLite backup and restore, plus JSON export. Export includes planner records. Backups contain personal data.

The planner processes due work on requests to its data endpoint or when `flask --app app planner-tick` runs. It does not run continuously on its own. A separately configured scheduler is needed for processing while the app is idle. Missed reminder intervals are skipped to avoid flooding. Recurring task catch-up is limited to 31 occurrences per tick.

## Mobile preview

The `mobile/` directory contains an Expo Router client with task creation, completion and local notification scheduling. It caches tasks in SQLite and queues changes for synchronization when the user reconnects in the app. A changed task can cause a conflict that requires review or discarding the pending change. The client has not been built or tested on a physical device.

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

The automated Flask tests use a temporary SQLite database within this repository. Browser checks in `tests/browser_check.py` require Playwright and its browser separately. The test suite does not establish PostgreSQL, mobile-device or live-host behavior.

## Project status

This is a development preview. The web application remains single-user. Multi-user accounts and isolation, production PostgreSQL migration, full mobile module coverage, offline habit editing, server push, dependable background scheduling, AI assistance and gamification remain unfinished. Expanded module workflows remain pending. Do not treat this preview as ready for shared public deployment.

No previous repository, live deployment or production database is used by this project. Existing personal records are not included. See [development notes](docs/DEVELOPMENT.md) for architecture and verification scope.
