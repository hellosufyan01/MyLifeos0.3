# MyLife OS 0.3

An independent development version of the Flask life-management application. The web interface retains the dashboard and 13 navigation modules. This repository also contains planning tools, a PWA shell and an Android development client.

## Try it online

**[Open the MyLife OS trial](https://mylifeos-trial-mp0t.onrender.com)**, tap **Create account**, and start. There is nothing to install. On a phone, Chrome's menu has **Add to Home screen**.

- This is a trial. Use made-up records only, and a password that you use nowhere else.
- The first load can take about a minute when nobody has used it for a while.
- The trial can't send password reset emails, so save your password.

## Run MyLifeOS on your computer

### Windows: one click

1. Install Python 3.11 or later from [python.org](https://www.python.org/downloads/windows/). Keep the Python Launcher (`py`) option enabled.
2. On GitHub, choose **Code → Download ZIP** on the `main` branch, and extract the complete folder. (A Git clone works too.)
3. Open the folder and double-click `Start_MyLife_OS.bat`.

On first launch, the script makes a private `.venv` in this project folder and installs the listed Python packages. Internet access is required for that first package download. It then starts MyLifeOS and opens the local dashboard in your browser at `http://127.0.0.1:5052`. Keep the launcher window open while using the app. Close it to stop the server.

If Python is missing or too old, the launcher displays what to install. If package installation fails, check the network and retry the same file; the existing environment is reused. The launcher does not require administrator access.

### macOS and Linux

Install Python 3.11 or later, download/extract or clone this repository, open a terminal in its folder, and run:

```sh
sh launch.sh
```

The script creates a project-local `.venv`, installs dependencies on first launch, and starts the browser. Internet access is needed for the initial install.

### Data and synchronization

The default database is the SQLite file `mylife_v03.db` beside the application. It is created and initialized automatically when the app starts for the first time. Later launches use the same file, so records persist. The one-click launchers deliberately use this local database and ignore `DATABASE_URL` and `MYLIFE_DATABASE` inherited from the computer. The database is excluded from Git. Back up the file before moving or deleting it.

Each computer has its own independent local database. A hosted database is **not required**. The optional `DATABASE_URL` selects a PostgreSQL database when the app is started with `python app.py` or a WSGI server. The test suite and the schema upgrade run against PostgreSQL 17 in CI. Neon itself has not been tested. [Cloud database and recovery](docs/CLOUD_AND_RECOVERY.md) explains backups, restoring, and moving local records to PostgreSQL.

The one-click launcher saves a copy of your database in `backups/` about once a day and keeps the newest 7. They are on the same computer, so also copy one somewhere else from time to time.

## Accounts

Every page and API now needs an account, and each account sees only its own records. **Upgrading an existing install: your old records are hidden until you claim them.** Follow [accounts and upgrading](docs/AUTHENTICATION.md) before first use. On a new install, choose **Create an account** on the first page. You can change your password or delete your account in Settings.

## Web features

- Dashboard, habits, tasks, finances, goals, analytics, fitness, nutrition, study, sleep, mood and journal, daily routine, and settings.
- Dashboard widgets can be shown or hidden in Settings. Daily highlights use recorded activity.
- Quick entry on the dashboard for expenses and water, with one-tap repeats of usual expenses.
- Routine templates: save a day, add it to another day, or have it added by itself on chosen weekdays.
- Select several records to finish, delete or move them together.
- Daily and weekly reports at `/reports`, with suggestions from simple rules. No AI is used.
- Planner at `/planner` for water logs, recurring tasks, subtasks, reminders and an in-app notification history.
- Task calendar and completion board at `/calendar`, linked from the planner.
- PWA manifest and service worker. Records can be added offline, and changes on an open page are kept on the device and sent later. Saved records are not shown offline. This needs HTTPS or `localhost`. Installation behavior varies by browser.
- Backup and restore (an SQLite file), plus JSON export. Each holds only the signed-in account's records. Backups contain personal data.

The local launcher and `python app.py` start a planner worker that runs every 30 seconds while the process is running. The planner also processes due work when its data endpoint is requested or when `flask --app app planner-tick` runs. WSGI hosting needs a separately managed scheduler. Missed reminder intervals are skipped to avoid flooding. Recurring task catch-up is limited to 31 occurrences per tick.

**Phone on the same network:** `Start_MyLife_OS_Phone.bat` serves the app without encryption. Use it only on your own home Wi-Fi, never on college, office or public Wi-Fi, where others could read your password.

## College demo

**Windows:** double-click `Start_MyLife_OS_Demo.bat`. **macOS and Linux:** run `sh launch.sh --demo`.

**If Windows blocks the file** (Smart App Control), leave that protection on. Open the project folder, right-click an empty area, choose **Open in Terminal** and run `py start.py --demo`. For the normal app, run `py start.py`.

This creates a new database of made-up records dated up to today and opens it at `http://127.0.0.1:5053`. The sign-in page is already filled in with the demo account, so choose **Sign in**. Your own data is not used, and the demo runs on its own port. Each start is a fresh copy, so changes made during a rehearsal do not carry over. Demo files are kept in `demo-data/`, which Git ignores, and can be deleted at any time.

Do one start with internet access beforehand, because the first run installs the Python packages.

To create a demo database without starting the app:

```powershell
.\.venv\Scripts\python.exe tools\seed_demo_database.py --database demo-data\mylifeos-demo.db
```

The seeder never replaces an existing file or the application's default database.

## Mobile preview

The `mobile/` directory contains an Expo Router client for life records, task calendars, planner items, settings and local notification scheduling. It caches records in SQLite and checks for changes when a screen becomes active and every 30 seconds while it is focused. Queued writes use operation identifiers and compare previous record snapshots. Conflicts are shown as pending changes for review and discard. The Android JavaScript bundle has been exported, but no APK or physical-device test has been completed.

```sh
cd mobile
npm install
npm run typecheck
npm start
```

The Android emulator can reach the host at `http://10.0.2.2:5052`, the app's default port. For another device, enter the reachable development server address in the app. For a preview APK, Expo documents an internal distribution build using the included `preview` profile. No cloud builds or subscriptions were started.

Expo lists up to 15 Android and 15 iOS builds per month on its free plan, with low-priority queues and a 45-minute build timeout. Free accounts do not incur overage charges. Paid plans can incur usage charges. The requirement for a payment card was not independently confirmed. See [Expo pricing](https://expo.dev/pricing), [billing FAQ](https://docs.expo.dev/billing/faq/) and [APK guidance](https://docs.expo.dev/build-reference/apk/).

## Tests

```sh
python -B -m unittest discover -s tests -v
```

The automated Flask tests use a temporary SQLite database within this repository. Set `MYLIFE_TEST_DATABASE_URL` to an empty throwaway PostgreSQL database to run them there. Mobile account-isolation tests run with `cd mobile && npm test` (Node 22). Browser checks in `tests/browser_check.py` require Playwright and its browser separately. The test suite does not establish Neon, mobile-device or live-host behavior.

## Project status

This is a development preview. Accounts and per-user ownership are implemented and tested, but not independently audited or run on a live host. Verified Neon migration, server push, hosted background scheduling, AI assistance and gamification remain unfinished. Mobile device behavior and production hosting remain unverified. Do not treat this preview as ready for shared public deployment. See [stability notes](docs/STABILITY.md).

No previous repository, live deployment or production database is used by this project. Existing personal records are not included. See [development notes](docs/DEVELOPMENT.md) for architecture and verification scope.
