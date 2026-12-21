# Development notes

## Architecture

The Flask application in `app.py` owns the existing Jinja pages and SQLAlchemy models. The field definitions in `SPECS` drive the record forms. The planner in `planner.py` adds tables and JSON endpoints for water, reminders, notices, recurring task series, occurrences and subtasks. The web calendar consumes the task API. The Expo client uses the same task endpoints.

The default SQLite file is new and local to this repository. The schema setup creates missing tables and advances the existing schema version for the task completion date. Existing application tables cover habits, tasks, expenses, income, budgets, goals, fitness, nutrition, study, sleep, mood, journal and routine. Related tables include habit check-ins, goal progress, preferences and schema versions. Planner tables use the `planner_` prefix.

## Verification scope

The Python tests exercise page rendering, existing record CRUD, habit check-ins, backup and restore on disposable data, schema version advancement, planner creation and completion, duplicate reminder checks, mobile operation retries and conflicts, and PWA assets. They do not validate real personal data or a production migration. Mobile dependencies were installed and TypeScript checks passed. APK generation and device behavior remain unverified.

## Remaining work

- Establish a multi-user ownership model and complete account workflows before sharing records with friends.
- Validate PostgreSQL against a disposable database and design a reversible, independently verified data migration before any production change.
- Expand the mobile client to the remaining modules and extend offline synchronization beyond task creation and completion.
- Complete reminder editing, delivery preferences, quiet hours, device notification testing and a continuously available scheduling arrangement.
- Extend dashboard customization, module-specific workflows, reports and calendar coverage.
- Add optional AI assistance and gamification after the core data model and workflows are established.

## Platform limitations

The PWA currently provides an installable shell and offline fallback. It does not provide offline editing or guaranteed background notifications. iPhone Home Screen behavior depends on the iOS version and permissions. Android local notification timing depends on operating system settings. No exact alarm behavior has been verified.

The Expo build configuration is provided for future use. Its SDK versions follow the [Expo SDK 54 template](https://github.com/expo/expo/tree/sdk-54/templates/expo-template-default). No build has been submitted and no paid service has been activated.
