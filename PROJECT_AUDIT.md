# MyLifeOS 0.3 project audit (Phase 1)

Audit date: 26 December 2026 (IST). Updated the same day after PR 1 was merged and the first fixes. Only disposable databases and accounts were used.

**Security detail is kept out of this file** because the repository is public. It gives the area, severity and status of each risk. Reproduction steps are held privately by the project owner.

**How to read this.** "Tested" means it was run during this audit. "Inspected" means it was read in source but not run. "Unverified" means neither could establish it. Finding IDs such as `D2` are used in [PRIORITY_ROADMAP.md](PRIORITY_ROADMAP.md) and [PHASE_TRACKER.md](PHASE_TRACKER.md).

## 1. Summary

- The application is real and works as a local, single-user web app. All 13 record types passed create, edit and delete, and every page loaded.
- **PR 1 is merged.** `main` at merge commit `25d4fee6149fffa6404f19967500d917750177f5` holds the app and is the college demo baseline.
- PR 1 has no login. PR 2 (`feature/auth-ownership`) adds login and per-user data, is still open, and conflicts with `main`.
- It is suitable for a demo on one laptop after the Critical items in the roadmap. It is not ready for public or shared use.
- The largest product gap is depth: most modules are the same generic form with a different set of fields.

| Audited code | Commit | Contents |
|---|---|---|
| `main` | `cb7a2a551b6c325766feb5a8d35be6cd864c98aa` | README only |
| PR 1, `codex/my-life-os-03` | `43e7b654249f248029dfb35c4d70d53317ae2701` (before the `C2` fix) | App, demo seeder, finance CSV, launchers |
| PR 2, `feature/auth-ownership` | `a6ad4ec80db2736dd423680c7ec1947cdeef05c7` | App plus accounts, ownership and CI |

The table shows the commits audited in Phase 1, before the merge. Sections 2 and 3 describe that code; later changes are listed in section 4a.

Line numbers below refer to PR 1 unless marked "PR 2".

## 2. Architecture

```
Browser (Jinja pages + plain JS)  --form POST / JSON-->  Flask: app.py + planner.py  -->  SQLAlchemy  -->  SQLite (default)
Expo app (SQLite cache + queue)   --/api/v1 JSON----->        |                                            PostgreSQL (DATABASE_URL)
                                                       30-second worker thread (local launch only)
```

| Part | Files | Notes |
|---|---|---|
| Backend | `app.py` (846 lines), `planner.py` (396) | One Flask module plus a planner registered into it. No blueprints. |
| Record engine | `SPECS` in `app.py` | One dictionary defines fields for 13 record types and generates tables, forms, validation and API. Adding a field is cheap, but needs a migration. |
| Web frontend | `templates/`, `static/` | Rendered by Flask, no build step. **Not a separate frontend**: page routes and JSON API share one app. |
| Mobile | `mobile/` | Expo SDK 54, Expo Router, 6 screens in PR 1 (7 in PR 2 with Account). |
| Hosting entry | `wsgi.py` | Does not start the reminder worker. |
| Accounts | PR 2: `auth.py`, `ownership.py`, `transfer.py` | Not in PR 1. |

### API routes (PR 1)

| Area | Routes |
|---|---|
| Pages | `/`, `/page/<section>`, `/planner`, `/calendar` |
| Form actions | `/record/<key>[/<id>]`, `/delete/<key>/<id>`, `/check/<id>`, `/preferences`, `/dashboard-widgets` |
| Data | `/backup`, `/restore`, `/export`, `/export/finances.csv`, `/history/<id>`, `/goal-history/<id>` |
| JSON | `/api/v1/` `revision`, `record-types`, `records/<key>`, `checkins`, `settings`, `tasks`, `tasks/<id>/complete`, `habits`, `planner`, `planner/<kind>[/<id>]` |
| Other | `/health`, `/sw.js` |

PR 2 adds `/login`, `/register`, `/logout`, `/forgot-password`, `/reset-password` and `/api/v1/auth/*`.

### Database

- 13 record tables, plus `checkin`, `goal_progress`, `preference`, `schema_version`, `change_version`, and 7 `planner_*` tables.
- Relationships: check-ins to habits, progress to goals, subtasks and occurrences to tasks, notices to reminders. SQLite foreign key enforcement is not switched on, so child clean-up depends on application code (inspected).
- Migrations are hand-written in `migrate()` (`app.py:138`) and run on every start. Schema is version 5 in PR 1 and 6 in PR 2. Upgrades are additive and SQLite is copied first. There is no Alembic and no downgrade.
- **Starting the app changes whatever database it is pointed at.** Never start a development checkout with a production `DATABASE_URL`.
- Dates are stored as text and most fields are nullable.

### Configuration

| Variable | In | Purpose |
|---|---|---|
| `DATABASE_URL`, `MYLIFE_DATABASE` | both | Database URL or SQLite path |
| `MYLIFE_HOST`, `MYLIFE_PORT` | both | Default `127.0.0.1:5052` |
| `MYLIFE_NO_BROWSER`, `MYLIFE_TEST_SERVER`, `MYLIFE_PHONE_LAUNCH` | launchers | Launch behavior |
| `MYLIFE_ENV`, `MYLIFE_SECURE_COOKIES`, `MYLIFE_TRUSTED_PROXIES`, `MYLIFE_ALLOW_REGISTRATION`, `MYLIFE_SESSION_*`, `MYLIFE_BASE_URL`, `MYLIFE_SMTP_*` | PR 2 | Accounts and hosting. See `docs/AUTHENTICATION.md` on that branch |

There is no `.env.example`. A pattern search of all branch history found no real secrets, only throwaway CI and test passwords.

## 3. Module audit

Tested for every record module: create, edit, delete, list through the API, and page load. Shared by all: search, date filter, delete confirmation, and a warning when the record changed elsewhere. "Manual work" is what the user must do by hand today.

| # | Module | Working | Incomplete | Bugs and usability issues | Manual work | Recommended |
|---|---|---|---|---|---|---|
| 1 | Dashboard | Progress ring, habit check-in, priorities, spending, deadlines, activity, highlights; widgets can be hidden | No reordering, no water or reminder widget | `M1` "Priorities" is ordered by newest, so Normal appears above High. No limit on that list | None to view | Sort by priority then due date; add water and next reminder |
| 2 | Tasks | Priority, category, due date, status filter, completion date, subtasks and recurring tasks (through Planner) | Subtasks and recurrence are not on the Tasks page. No reopen on the calendar or in the mobile task list | `H1` recurrence uses the UTC date. `M7` title limit is 250 in the form, 120 in the API | Completing needs the edit form on this page | One-tap complete; bring subtasks and repeat here |
| 3 | Habits | Daily check-in, back-dated check-in, streak, rate, history calendar | No weekly targets or schedules | Negative habits count as success when checked in, same as positive ones. Future dates are accepted | Daily check-in per habit | Frequency targets; clear meaning for negative habits |
| 4 | Goals | Progress %, history, period, status, dates | Milestones are plain text. No link to tasks or habits | Target before start is accepted. 100% stays "Active" | Progress is typed by hand | Milestone checklist that drives progress |
| 5 | Finance | Income, expenses, budgets, month and year totals, CSV export with date range | No category budgets, recurring items or currency setting | `H3` budget month accepts any text, and two budgets for one month are added together. An expense with no date is left out of totals | Every transaction typed; month typed as `YYYY-MM` | Month picker, one budget per month, category breakdown |
| 6 | Analytics | 8 bar charts for today, 7 days, 30 days, 12 months | No comparisons, insights, or export. No mood, water or nutrition | "Goal progress totals" adds percentages together (two goals at 50% show 100) | None | Averages for goals and sleep; category chart |
| 7 | Fitness | Exercise, sets, reps, minutes, 7-day minutes | No weight, distance, calories, plans | Sets and reps are not used anywhere | Full entry each time | Weight field, repeat last workout |
| 8 | Nutrition | Meal, quantity, protein, water | No calories, carbohydrate, fat, daily totals or targets | `M2` water here and water in Planner are separate and never added. No summary cards | Nutrition values looked up and typed | Calories, daily total, one water log |
| 9 | Study | Subject, topic, minutes, completed, 7-day minutes | No timer, timetable, exams | 100,000 minutes in a day is accepted | Minutes typed | Focus timer that logs a session |
| 10 | Sleep | Bed and wake time, duration in totals and charts | No quality score or target. Duration is not shown on the record | A 40-day sleep is accepted. Bed and wake may be empty | Two date-times each night | Show duration, default to last night, cap at 24 h |
| 11 | Mood and Journal | Mood, stress, energy, journal, month calendar | No trend chart, prompts or journal lock | No separate privacy lock (`C3`) | Daily entry | Mood trend; needs PR 2 before sharing |
| 12 | Daily Routine | Activities with start, end, completed, 7-day minutes | Not a repeating routine: each day is entered again | None open. `C2` demo records fixed | Re-enter every day | Routine templates that repeat |
| 13 | Planner | Water log, recurring tasks, reminders, notices, subtasks | A recurring series can be paused but not edited or deleted | `H1`, `M3` | Page must be open or the app running | Delete a series while keeping history |
| 14 | Calendar | Month, week, day; search; board; complete a task | Tasks only: no goals, routines, reminders. No drag or add | Tasks without a due date appear only on the board | None | Show goal dates and reminders |
| 15 | Settings | Display name, widgets, backup, restore, JSON export | No theme, currency, timezone or notification settings. PR 2 adds sign-out | None found | Backups are manual | Timezone setting (also helps `H1`) |
| 16 | Reminders and Notifications | Once, daily, interval, active hours, pause, edit, skip when water target met | No snooze, push, email or sound | `H2` notices are only a list on the Planner page; nothing alerts the user | Must open Planner to see them | Browser notification while open, then push |

## 4. Tests

Environment: Linux, Python 3.13.18, Node 22.24.0, Chromium. Dependencies installed fresh.

| Check | PR 1 `43e7b65` | PR 2 `a6ad4ec` |
|---|---|---|
| Backend tests, SQLite | **31 passed**, 0 failed, 0 skipped | **94 passed**, 0 failed, 0 skipped |
| Backend tests, PostgreSQL 16 | Not run | **91 passed, 3 skipped** (SQLite-file tests), 0 failed |
| Upgrade from previous release | Covered by unit tests | Passed on SQLite and PostgreSQL: 22 collections, 83 rows intact |
| Browser workflow, widths 320 to 1280 px | Passed | Passed, including sign-up and sign-out |
| Startup, first-run database, second launch | Passed | **Could not run here**: the script needs Windows `cmd`. Passed in GitHub Actions |
| Mobile type check | Passed | Passed |
| Mobile tests | None exist | 8 passed |
| Android JavaScript export | Not run | Passed |
| Android native project generation | Not run | Passed, `allowBackup="false"` present |
| `pip-audit` on `requirements.txt` | Same file as PR 2 | No known vulnerabilities |
| GitHub Actions | **No workflow on this branch** | 7 of 7 jobs passed on the head commit |

The browser script asks for Google Chrome. It was run unchanged through a small wrapper that used Chromium.

### After the demo data fix (PR 1, commit `facca32a51d8e9a945480f23245d2e0dc2f2d386`)

| Check | Result |
|---|---|
| Backend tests, SQLite | **33 passed**, 0 failed, 0 skipped (31 existing, 2 new) |
| New tests against the old generator | Failed as expected, which confirms they detect the fault |
| Browser workflow, startup check | Passed |
| Generated routines | 28 records, 4 a day for 7 days, 135 or 165 minutes a day, 1,095 minutes in total on this run |
| Browser: edit and save a seeded routine | Saved; start and end shown correctly |
| 16 pages opened with demo data | All loaded, no JavaScript errors |
| All other demo tables, old generator against new | Identical apart from creation timestamps |

Weekdays total 165 minutes and weekend days 135, so any 7-day set totals 1,095. Mobile and PostgreSQL checks were not repeated because nothing they use changed.

### Extra probes

| Probe | Result |
|---|---|
| Demo database, 18 pages and downloads | All returned 200 |
| PR 2: private routes while signed out | Refused |
| PR 2: one user changing another user's record | Refused |
| PR 2: cross-site request protection | Working |
| Trial merge of PR 1 and PR 2: finance CSV | Each user got only their own rows; signed out got 401 |

**Not verified:** installing an APK, any physical phone, iPhone, notification delivery, real SMTP, Neon, any live host or proxy, load, the Windows and macOS launchers, accessibility with a screen reader.

## 4a. Changes since the audit

| Change | Findings | Commit |
|---|---|---|
| Routine demo data | `C2` | `facca32a51d8e9a945480f23245d2e0dc2f2d386` (merged) |
| PR 1 merged into `main` | `C1` | `25d4fee6149fffa6404f19967500d917750177f5` |
| One-click demo with fresh data, CRLF batch files, urgent-first priorities, mobile port, favicon, automatic checks | `C2`, `M1`, `H5` (port), `L1` (favicon) | `d5d812af9f3dac5d63d627cdf85d738e53326eb1` |
| Local dates for recurring tasks, input checks, JSON errors, title limits, service worker updates | `H1` (local use), `H3`, `H4`, `M7`, `M8` | `6e8a3afa046db1db4b33ad091eba506dace59102` |

The last two are on branch `claude/project-thread-bj6b6y`, waiting for review.

| Check | `main` after the merge | Work branch |
|---|---|---|
| Backend tests, SQLite | 33 passed, 0 failed, 0 skipped | 40 passed, 0 failed, 0 skipped |
| Browser workflow | Passed | Passed, with new budget checks |
| Demo path: dashboard, habit, task, calendar, finance, CSV, planner, routine, analytics | 13 of 13 passed | 13 of 13 passed |
| Startup check | Passed | Covered by the launcher check |
| `launch.sh` with a new environment | Passed before the merge | Passed with `--demo` |
| Mobile type check | Passed before the merge | See the pull request checks |

**Remaining parts of fixed findings.** `H1`: the app uses the computer's own timezone. A hosted server shared by people in different places still needs a timezone per user. `H3`: very large numbers on PostgreSQL were not tested. `H5`: plain HTTP in installed builds still needs a device test.

## 5. Findings

These are the original descriptions. See section 4a for what has been fixed.

### Critical (demo)

**C1. The default branch is empty.** `main` has only `README.md`. Anyone opening or downloading the repository sees no app. *Fix:* review and merge PR 1.

**C2. Demo data faults: routine records fixed, two launch steps remain.**
- **Fixed in `facca32a51d8e9a945480f23245d2e0dc2f2d386`.** *Root cause:* the generator wrote routine times as `20:30`, while the app stores a full date and time. It wrote straight to the database, so the app's validation never saw the mistake. The 7-day summary skipped the rows, and the edit form could not load or save them. *Fix:* realistic activities with full date-times, and every seeded record now passes through the app's own validation.
- **Open.** Data is anchored to the day it was made. Seed it on the morning of the demo.
- **Open.** The one-click launchers use the normal local database, not the demo one. Use `python launcher.py` as the README says.

**C3. PR 1 is a single-user app with no login.** As the README says, use it only on your own computer. *For the demo:* the standard local launcher and synthetic data only, never the phone launcher on shared Wi-Fi. *Lasting fix:* PR 2. Severity: critical if the app is reachable by others. Status: open.

### High (before public beta)

**H1. Recurring tasks run on UTC dates.** `planner.py:153`, PR 2 `planner.py:184`. Tested at 04:48 IST: a daily task starting that day was not created, because the server compared against the previous UTC date. In India this affects midnight to 05:30. Related: `date.today()` uses the server's timezone, so a UTC host would show the wrong "today" for the dashboard, streaks and budgets in the same hours. *Fix:* store a timezone per user and use it for every "today".

**H2. Reminders do not reach the user.** They only create an entry on the Planner page. There is no browser notification, push or email code. The mobile app schedules a separate generic one-off alert that is not linked to reminders, and sets no foreground notification handler. Hosted servers never run the worker unless a scheduler calls `flask --app app planner-tick`. *Fix:* browser notifications first, then native reminders from real data, then a hosted scheduler.

**H3. Validation gaps.** `app.py:194`, both branches. Tested.

| Input | Result |
|---|---|
| Budget month `banana` | Accepted, never counted |
| Two budgets for one month (500 + 300) | Silently added to 800 |
| Goal target before start, 40-day sleep, 100,000 study minutes | Accepted |
| Some malformed or out-of-range values | Server error instead of a clear message |

This affects both PRs. *Fix:* range limits, cross-field checks, and a JSON error handler.

**H4. Installed apps keep old styling.** `static/sw.js` serves CSS from a cache named `mylife-static-v1` that never changes. Tested: after editing `style.css`, the browser still received the old file. *Fix:* versioned cache name and removal of old caches on activation.

**H5. The mobile app does not connect by default.** `mobile/lib/api.ts:4` uses port 5000, the server uses 5052. `app.json` does not allow plain HTTP, so an installed release build is expected to refuse a `http://` LAN address; this needs a device to confirm. *Fix:* correct the port, and use HTTPS or a development-only exception.

**H6. Mobile dependency advisories.** `npm audit` on PR 2's lockfile reports 13 packages: 6 high, 7 moderate, 0 critical. Older documents say 23; the advisory data has changed since. *Fix:* planned Expo SDK upgrade, not `npm audit fix --force`.

**H7. Account features to finish before hosting PR 2.** Email verification, password change, account deletion and optional multi-factor sign-in. Hosting settings, stored-data protection and database-level isolation also need review. No independent security review has been done. Severity: high. Status: open.

**H8. Backup limits.** PR 1 restore replaces the whole database for everyone, and backup works on SQLite only. PR 2 restores one account and works on both. There are no scheduled backups or off-machine copies. PR 1 safety copies, and PR 2 migration and claim copies, are never pruned. Restoring in PR 2 discards operation ids, so a phone change in mid-retry can be applied twice.

**H9. No deployment setup.** No host configuration, production server in `requirements.txt`, scheduler, monitoring or error tracking. Only two of four Python dependencies are pinned and SQLAlchemy is not listed directly.

### Medium

- **M1.** Dashboard priorities are not ordered by priority.
- **M2.** Water is recorded in two unconnected places.
- **M3.** Viewing the planner also runs due work, so reading the page can create records. Catch-up creation needs a limit.
- **M4.** Offline is limited. The web app shows a fallback page only. The service worker needs HTTPS or localhost, so it will not work on a phone using `http://` LAN. Mobile conflicts can only be discarded and typed again.
- **M5.** Every page loads all records; there is no pagination. Habit overview cost grows with habits times check-ins. Not load-tested.
- **M6.** Stored operation ids are never cleaned up.
- **M7.** Task title limits differ between form and API.
- **M8.** Failed requests from the browser show raw errors when the reply is not JSON. Unknown `/api` paths return HTML.
- **M9.** Tests do not cover accessibility, calendar rollover at midnight, or the mobile screens.

### Low

- **L1.** Leftover "0.2" text in `app.py` and the restore error; no favicon (404 in the console); no `LICENSE`; Planner icon differs from the others.
- **L2.** Existing documents overlap and contradict each other: `HANDOFF.md`, `docs/HANDOVER.md`, `docs/PROJECT_STATUS.md`. One includes a local computer path that should be removed.

## 6. Missing functionality

No code exists for: push notifications, snooze, calorie tracking, study timer, repeating routines, milestone tracking, category budgets, recurring transactions, PDF reports, cross-module calendar, theme or currency settings, AI assistant, gamification, sharing, calendar or bank import.

## 7. PR 1 and PR 2

> **Update, 26 December 2026:** the integration described here is done on `feature/accounts-integration`, including the demo seeder, password change and account deletion. PR 2's own branch is unchanged. A human security review is still needed. The text below records the state at the time of the audit.

**How they relate.** Both grew from `f252a52`. PR 1 then gained 12 commits and PR 2 gained 10. PR 2 targets PR 1's branch. GitHub reports PR 1 as mergeable and PR 2 as conflicting. Neither has reviews or comments.

**Trial merge** (local, discarded):

| Item | Result |
|---|---|
| Text conflicts | `app.py`, `README.md`, `HANDOFF.md` |
| `app.py` | One region. Both sides only add code there, so keep both |
| Hidden break 1 | `tests/test_app.py` loses `import tempfile`, which the demo test needs |
| Hidden break 2 | **The demo seeder stops working.** It creates records with no user, which PR 2 refuses |
| Test result | 97 run, 96 passed, 1 failed (the seeder test) |
| Finance CSV | Correctly limited to the signed-in user |

**Recommended order. Each merge needs the owner's approval.**

1. Fix `C2` on PR 1's branch, with a test. **Done.**
2. **Done.** Review and merge PR 1 into `main` with a **merge commit**. Squashing would discard the shared history and make PR 2 harder to merge.
3. Point PR 2 at `main` and merge `main` into it. The trial merge above predates later fixes, so expect more overlap in `app.py`, `planner.py`, `tests/` and the CI workflow. Keep both sides in `app.py`, carry the later fixes forward, restore the import, and make the seeder create a demo account and write as that user.
4. Add a finance CSV isolation test, and check demo pages after sign-in.
5. Require all CI jobs to pass, get a human security review, then merge PR 2.
6. For any existing data: copy the database, start the new version, register, then run `claim-legacy-data`. Old records stay hidden until claimed.

**Demo choice.** Demonstrate from PR 1 if time is short. Use PR 2 only if steps 3 to 5 are finished and rehearsed.

**Earlier restriction.** `docs/HANDOVER.md` says a previous agent's automated review blocked it from writing authentication code. That is a note from that tool, not a repository setting. The owner has since asked for the authentication work to be integrated.
