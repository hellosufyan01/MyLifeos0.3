# Priority roadmap

Findings from the Phase 1 audit. Details are in [PROJECT_AUDIT.md](PROJECT_AUDIT.md). Fixed so far: the routine records in `C2`.

## Critical: before the college demo

| ID | Problem | Where | Fix | Done when |
|---|---|---|---|---|
| C1 | `main` is empty; the app is only on PR branches | GitHub | Review and merge PR 1 with a merge commit | A fresh download of `main` starts the app |
| C2 | **Routine records fixed.** Still open: demo data goes stale after a day, and one-click launch does not open it | `Start_MyLife_OS.bat`, `launch.sh` | Add a demo launcher; seed on the day | One step opens fresh demo data |
| C3 | PR 1 has no login | Whole app | For the demo: laptop only, synthetic data only. Lasting fix is PR 2 | Demo runs on the local launcher |
| C4 | The demo has not been rehearsed on the presenting laptop | Presenting laptop | Run the checklist below | Two clean run-throughs |

### Demo checklist

1. The day before: install on the presenting laptop with internet, and start it once.
2. That morning: seed a new file from the project folder.
   ```powershell
   $db = "demo-data\demo-$(Get-Date -Format yyyyMMdd).db"
   .\.venv\Scripts\python.exe tools\seed_demo_database.py --database $db
   $env:MYLIFE_DATABASE = (Resolve-Path $db).Path
   .\.venv\Scripts\python.exe launcher.py
   ```
3. Start with `launcher.py` as above, not the one-click file.
4. Suggested path: Dashboard, check in a habit, add a task, Calendar, Finance and CSV, Analytics, Planner water log.
5. Daily Routine now works: open today's activity, tick Completed and save.
6. Do not show the phone app or claim phone notifications: neither has been tested on a device.

These commands were assembled from the README and scripts. The seeder and launcher were tested on Linux, not on Windows.

## High: before public beta

| ID | Problem | Fix |
|---|---|---|
| H0 | PR 2 conflicts with PR 1 and breaks the demo seeder | Follow the sequence in PROJECT_AUDIT.md section 7 |
| H1 | Recurring tasks and "today" use the wrong date between 00:00 and 05:30 IST (hosted "today" too) | Per-user timezone |
| H2 | Reminders never alert the user | Browser notifications, native reminders, hosted scheduler |
| H3 | Budget, goal, sleep and number validation gaps; some inputs return a server error | Range and cross-field checks, JSON error handler |
| H4 | Installed web app keeps old CSS | Versioned service worker cache |
| H5 | Mobile default port is wrong; plain HTTP likely blocked in release builds | Port 5052, HTTPS, device test |
| H6 | 13 vulnerable mobile packages (6 high) | Planned Expo SDK upgrade |
| H7 | Account features and hosting settings are unfinished | Complete account lifecycle and get an independent review |
| H8 | No scheduled or off-machine backups | Automatic backup and a tested restore |
| H9 | No hosting configuration, scheduler or monitoring | Staging first, with pinned dependencies |

## Medium: important improvements

| ID | Improvement |
|---|---|
| M1 | Sort dashboard priorities by priority and due date |
| M2 | One water log shared by Nutrition and Planner |
| M3 | Move due-work processing out of page reads; limit catch-up tasks |
| M4 | Wider offline support and side-by-side conflict review on mobile |
| M5 | Pagination and faster habit statistics |
| M6 | Clean up old operation ids |
| M7 | Same title limits in form and API |
| M8 | Clear error messages; JSON errors for the API |
| M9 | Accessibility, midnight and mobile screen tests |
| M10 | Module depth: repeating routines, calories and daily totals, study timer, milestones, category budgets, sleep duration |

## Low: future enhancements

| ID | Enhancement |
|---|---|
| L1 | Favicon, licence, old version text, matching Planner icon |
| L2 | Merge the overlapping documents into one set |
| L3 | Theme, currency and layout options |
| L4 | PDF reports and insights |
| L5 | AI assistant, only if it fits the no-paid-services rule |
| L6 | Achievements, calendar import, sharing |
