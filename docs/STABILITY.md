# Stability and synchronization

## Local operation

The Windows launcher and `python app.py` run the planner worker while the application process is alive. It checks due items every 30 seconds. The planner endpoint and `flask --app app planner-tick` can also process due work. A hosted WSGI process does not start the worker automatically. Hosting needs a separate scheduler if work must run while no requests are active.

Daily reminders retain their configured local clock time after delayed processing. Interval reminders use their active window. Missed intervals are skipped. The system creates in-app notices. Native local notifications are scheduled separately on the device.

## Synchronization

The web pages check the server revision every 15 seconds while visible. An open form or edited input prevents automatic reload and displays a refresh button. Mobile screens cache data locally and check on focus, on app activation and every 30 seconds while focused. Pending writes are stored in SQLite and retried after reconnection. A rejected change remains in the pending list for review and discard. After discarding, re-enter the change against the current server record.

The server remains the source of truth. Record updates compare the cached snapshot to the current record. Operation identifiers make repeated submissions idempotent. These behaviors have automated server tests. Physical-device offline and concurrent-edit behavior remain unverified.

## Data recovery

SQLite upgrades save and check a pre-migration backup. Restore checks the uploaded file, saves a copy of the signed-in account's records, and replaces only that account's records in one transaction. Backups contain personal records. Test recovery with a disposable copy before relying on it. PostgreSQL backup and migration workflows have not been verified.

For a rollback, stop the application first. Keep a copy of the current database and use the pre-migration backup with the matching earlier application version. Avoid replacing a database that is open in another process.

## Remaining limitations

- Account limitations are listed in [AUTHENTICATION.md](AUTHENTICATION.md). No independent cybersecurity audit has been done.
- Android bundling and TypeScript checking do not establish APK installation, notification delivery or device synchronization.
- The iPhone PWA has an offline fallback, without offline editing. Native device testing remains outstanding.
- Hosted scheduling, server push, AI and gamification remain unfinished.
- The schema upgrade is additive and tested on SQLite and PostgreSQL 17. Neon and simultaneous writes under load remain unverified.
