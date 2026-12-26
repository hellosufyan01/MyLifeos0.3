# Development notes

## Architecture

The Flask application in `app.py` owns the existing Jinja pages and SQLAlchemy models. The field definitions in `SPECS` drive the record forms. The planner in `planner.py` adds tables and JSON endpoints for water, reminders, notices, recurring task series, occurrences and subtasks. The web calendar consumes the task API. The Expo client uses the same task endpoints.

The default SQLite file is local to this repository. Schema version 5 retains the earlier task completion and change-tracking migrations and stores reminder clock times for recurring schedules. Existing application tables cover habits, tasks, expenses, income, budgets, goals, fitness, nutrition, study, sleep, mood, journal and routine. Related tables include habit check-ins, goal progress, preferences and schema versions. Planner tables use the `planner_` prefix.

`automation.py` holds routine templates, quick entry, bulk actions, reports and suggestions. Work that must run on schedule is added to `app.extensions["due_work"]`. `database_copy.py` copies the whole database for backups and moves.

`auth.py` holds accounts and sessions, `ownership.py` the per-user rule, and `transfer.py` per-user backup and restore. Schema version 6 adds owners; see [AUTHENTICATION.md](AUTHENTICATION.md).

## Verification scope

The Python tests exercise page rendering, existing record CRUD, habit check-ins, backup and restore on disposable data, schema version advancement, planner creation and completion, duplicate reminder checks, mobile operation retries and conflicts, and PWA assets. They do not validate real personal data or a production migration. Mobile dependencies were installed and TypeScript checks passed. APK generation and device behavior remain unverified.

## Remaining work

- Get an independent security review before sharing with other people.
- Validate the upgrade on a Neon branch and design a reversible, independently verified data migration before any production change.
- Verify mobile workflows and offline synchronization on actual devices.
- Complete delivery preferences, quiet hours, device notification testing and a hosted scheduling arrangement.
- Extend dashboard customization, module-specific workflows, reports and calendar coverage.
- Add optional AI assistance and gamification after the core data model and workflows are established.

## Platform limitations

The PWA currently provides an installable shell and offline fallback. It accepts new records offline, but does not show saved records or guarantee background notifications. iPhone Home Screen behavior depends on the iOS version and permissions. Android local notification timing depends on operating system settings. No exact alarm behavior has been verified.

The Expo build configuration is provided for future use. Its SDK versions follow the [Expo SDK 54 template](https://github.com/expo/expo/tree/sdk-54/templates/expo-template-default). No build has been submitted and no paid service has been activated.
