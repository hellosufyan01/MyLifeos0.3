# MyLifeOS 0.3 Technical Audit

Read-only source and CI review. Findings distinguish checked code/tests from unavailable external validation.

## Backend and API

- `app.py` provides the Flask app, dynamic SQLAlchemy record models, schema migrations, dashboards, analytics, generic CRUD, settings, export, and restore routes.
- `planner.py` provides task APIs, water logs, recurring task series, reminders, notices, subtasks, and a process-local worker.
- `wsgi.py` exposes the Flask application. The old local launcher starts the worker; WSGI does not provide persistent background scheduling.
- PR #2 adds auth routes/session lifecycle and scopes routes to account ownership. Its CI passes. The current `codex` branch has not incorporated these changes.
- The current API and forms are generic for several modules; navigation coverage is not equivalent to every requested module workflow.

## Frontend, modules, and current feature state

| Feature | State | Evidence and limitation |
|---|---|---|
| Dashboard | Implemented and tested | Real-record summaries and widget preferences; browser/backend tests pass. |
| Tasks | Implemented and tested | CRUD, priorities/dates, completion, filter/search, calendar/board, subtasks, recurring series; advanced recurrence/history incomplete. |
| Planner | Implemented, partly tested | Water logging, reminder create/edit/pause/resume, notices and worker; water-target rescheduling, snooze, quiet hours, hosted delivery incomplete. |
| Habits | Implemented and tested | Records, check-ins, history/streak summaries; advanced schedule/frequency support incomplete. |
| Finance/budgets | Partial | Income, expenses, budgets and summaries exist. CSV export with date-range filtering and formula escaping is implemented and tested; PDF, savings/net-worth, recurring transaction and alert flows remain incomplete. |
| Goals | Implemented, partial depth | Record/progress history and charts tested; rich milestones/automatic progress incomplete. |
| Analytics | Implemented and tested | Daily/weekly/monthly/yearly aggregates/charts; not all desired metrics/reports exist. |
| Fitness | Partial | Generic exercise/workout records; schedules/library and richer analytics incomplete. |
| Nutrition | Partial | Meal/quantity/protein/water fields; calories and nutrition database/targets incomplete. |
| Study | Partial | Subject/topic/session records; timetable, Pomodoro, exam/revision flows incomplete. |
| Sleep | Partial | Bed/wake logs and duration calculations; full schedule/history summaries need broader tests. |
| Mood/journal | Partial | Mood and journal records/calendar exist; privacy depends on PR #2 ownership. |
| Daily routine | Partial | Generic routine records; schedule/time blocking/check-in depth incomplete. |
| Calendar | Implemented and tested | Task calendar/board with search/completion; not a cross-module event calendar. |
| Settings | Partial | Display name/widgets in base app; account controls in PR #2, not merged. |
| Authentication | Implemented in PR #2, not integrated | PR #2 includes registration, login, reset, server sessions, CSRF, rate limits. External mail and production behavior unverified. |
| Ownership/isolation | Implemented in PR #2, not integrated | Owner columns, query guard, scoped transfer and tests; application-level, no DB RLS. |
| Mobile | Partial | Expo task/record/planner/calendar/settings screens. PR #2 adds account flow and secure-store token. CI export/prebuild passes; device not tested. |
| Offline sync | Partial | SQLite cache and pending queue with retries/conflict review; cache is unencrypted and all modules/device lifecycle are not covered. |
| PWA | Partial | Manifest/service worker/offline fallback; offline record editing, iOS install and notifications unverified. |

## Database and migrations

- SQLite is the local tested default. The current base schema is version 5; PR #2 adds version 6 ownership/auth tables and is additive by description/tests.
- PR #2 CI ran migration/upgrade tests on SQLite and PostgreSQL 17, including prior-release data. Neon was not tested.
- Legacy data remains unowned/hidden after PR #2 schema upgrade until the console claim command assigns it. The app migrates the database pointed to at startup; use only a disposable database for tests.
- PR #2 backup/restore scopes account records. Backups are unencrypted and restore depends on writable disk; operation-id loss may allow retry duplication. Pre-migration copies are not pruned.

## Security findings

- PR #2's auth code uses hashed random session/reset tokens, `HttpOnly`/`SameSite` cookies, session expiry/rotation, CSRF checks, password hashing, and database-backed rate limiting.
- Registration is enabled by default unless turned off; duplicate-account responses reveal email registration. No email verification, MFA, password change, or account deletion is implemented.
- Ownership is enforced in application code; nullable owner IDs remain for legacy unclaimed rows. No database row-level security exists.
- Mobile local cache and pending queue are not encrypted. Server revocation does not erase phone-held data.
- Backup copies are unencrypted. Reset mail failure is logged without durable retry; real SMTP was not tested.
- `MYLIFE_TRUSTED_PROXIES` controls Werkzeug `ProxyFix` for forwarded IP/protocol/host and defaults to 0. Correct hop count and proxy header sanitization are deployment-specific and untested. Rate limits use `request.remote_addr`, so a proxy misconfiguration can combine or spoof client IP buckets.
- The previous automated security review rejected further security functionality and prohibited bypass. This audit made no security changes.

## Dependencies and advisories

- PR #2 mobile manifest uses Expo SDK 54 (`expo ~54.0.38`) and SDK-aligned native packages, including `expo-secure-store ~15.0.8`.
- **Verified locally** with `npm audit --json` against PR #2's exact lockfile: 23 package entries (19 high, 4 moderate, 0 critical). Five are direct (`expo`, `expo-constants`, `expo-linking`, `expo-notifications`, `expo-router`); 18 are transitive, including Expo CLI/config/prebuild/fingerprint/asset and `decode-uri-component`, `glob`, `image-size`, `minimatch`, `plist`, `postcss`, `query-string`, `semver`, `simple-plist`, `tar`, `xcode`.
- npm's suggested Expo/router remediations jump to major SDK versions (reported Expo 52 or 58 targets); these are not safe drop-in updates for the current SDK 54 app. No dependency or lockfile change was made.
- Expo Doctor and local mobile checks were not rerun because there was no dependency change and no local dependency install. Existing PR #2 CI mobile checks remain the evidence.

## Testing and CI gaps

- Local base checks: 28 backend tests, browser checks, mobile typecheck, and Windows startup/duplicate-instance check passed.
- Current branch after finance CSV date-range filtering and synthetic demo seeder: **31 backend tests passed** and browser workflow **passed**. The seeder regression test verifies the generated database has module data, selected routes render against it, and rerunning refuses to overwrite the existing file.
- README documents how to create and select a separate ignored demo database. The generator writes only to the explicit target and protects the default application database.
- A local `npm run typecheck` attempt could not execute because `mobile/node_modules` is absent (`tsc` not recognized). No dependency installation was performed.
- PR #2 GitHub Actions run `51155090208`: SQLite 94/94 on Python 3.11 and 3.13; PostgreSQL 94 with 3 SQLite-only skips; upgrade, browser, mobile, Android export/prebuild, and Windows jobs passed.
- Local PR #2 worktree after test-only timezone fixture correction `a6ad4ec`: **94 passed** on disposable SQLite. Initial 3 failures came from fixtures using local calendar dates with a UTC scheduler; no application data-isolation defect was established.
- PR #1 has no workflow result surfaced in the repository query; its source checkpoint passed local checks above.
- No independent security audit, real SMTP, Neon, reverse-proxy, staging, physical Android, or iPhone PWA test.
- Proxy hop/forwarded-header tests and encrypted-cache/backup behavior are not demonstrated by current CI.

## Demo-readiness increment

- A synthetic SQLite fixture can now be generated with `python tools/seed_demo_database.py --database demo-data/mylifeos-demo.db`; records cover the dashboard, finance, goals, habits, study, fitness, nutrition, sleep, mood/journal, routine, tasks, and planner.
- The generator never copies from the app's existing DB. It refuses to target the default DB and uses exclusive publication so an existing target is not replaced.
- Verified routes against generated data: dashboard, finance, analytics, sleep, tasks, planner, and calendar. This proves route rendering with the fixture, not completeness of every module's product workflow.
- An actual demo database was not retained in the repository; `*.db` is ignored. Owners can reproducibly generate local demo data from the committed script.

## Portable local setup

- `Start_MyLife_OS.bat` checks for Python 3.11+, creates `.venv` beside the project if missing, installs `requirements.txt` when core/required imports are absent, clears inherited database URL overrides, and runs `launcher.py` from the repository folder.
- `launch.sh` provides the same local setup path for macOS/Linux using Python 3.11+.
- The app's default SQLite path is based on `Path(__file__).resolve().parent`, not the shell's current directory. Startup calls `db.create_all()` and applies additive schema migrations. Local startup and first-run schema creation were verified with a disposable path using `tests/startup_check.py`.
- A truly fresh venv could not install requirements in this terminal because DNS resolution to the package index failed. Therefore package installation on another computer is documented but not verified here. First setup needs internet access and a supported Python installation.
- The POSIX `launch.sh` path is documented but was not executed or syntax-checked here because no `sh` executable is available in this Windows environment.
- No hosted service is required for a single computer. Each clone has its own SQLite file; shared cloud database, account isolation, and cross-computer synchronization are not implemented on this branch.
- The one-click launcher deliberately clears `DATABASE_URL` and `MYLIFE_DATABASE` to prevent a local machine's inherited settings from redirecting this checkout's default launch to another database. Advanced manual database configuration remains possible outside the one-click flow.
