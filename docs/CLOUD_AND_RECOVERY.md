# Cloud database, backups and recovery

SQLite stays the default for one computer. PostgreSQL, such as Neon, is for a hosted copy. The tools below were tested on SQLite and a local PostgreSQL server. **They have not been tested on Neon or on a real host.**

## Backups

| What | How | Keeps |
|---|---|---|
| Personal computer | The launcher makes `backups/auto-*.db` about once a day, when you open the app | 7 |
| Any server | `flask --app app backup-database --folder FOLDER` | 14, or `--keep N` |
| One person | Settings, **Download SQLite backup** | Their own file |

- Each server backup holds every account in one SQLite file, and is compared with the database before it is kept.
- It holds private records and password hashes. It is not encrypted. Keep it private and store a copy on another machine.
- Sign-in sessions and reset links are left out, so everyone signs in again after a restore.
- On a host, run the backup daily with the host's scheduler and use a folder that survives restarts.

## Restore

Restoring always goes into a **new, empty** database, so a mistake cannot overwrite good data.

1. Stop the app.
2. Choose an empty target: a new `MYLIFE_DATABASE` path, or a `DATABASE_URL` for an empty database.
3. Run `flask --app app import-database backups/server-....db`. It checks every table and changes nothing if anything differs.
4. Start the app with the same setting, sign in and check your records.
5. Keep the old database until you are sure.

To return to the default file on a personal computer, rename the damaged `mylife_v03.db`, then run the import without setting either variable.

Practise this before you need it. The automatic tests run the same drill: back up, restore into an empty database, compare.

## Move from SQLite to PostgreSQL

1. Create an empty PostgreSQL database. On Neon, make a separate branch for a first trial.
2. Stop the app and copy `mylife_v03.db` somewhere safe.
3. Set `DATABASE_URL` to the new database, privately. Never put it in Git, an issue or a chat.
4. Run `flask --app app import-database mylife_v03.db`. The file is only read. Older versions are upgraded in a temporary copy.
5. If the records are from before accounts existed, create your account and run `claim-legacy-data`.
6. Start the app with the same `DATABASE_URL` and check your records.

The import stops without changing anything if the target already holds data, or if a value does not fit.

## Hosting

`Dockerfile` runs the app with Gunicorn as a normal user. It works on hosts that accept a container. It contains no records or secrets.

| Setting | Value |
|---|---|
| `DATABASE_URL` | The PostgreSQL address, as a host secret |
| `MYLIFE_TRUSTED_PROXIES` | `1` on most hosts, which put one proxy in front |
| `MYLIFE_BASE_URL` | The public `https://` address |
| `MYLIFE_ALLOW_REGISTRATION` | `0` until the app is ready for other people |
| `MYLIFE_OPERATOR`, `MYLIFE_CONTACT`, `MYLIFE_POLICY_DATE` | Who runs the service, how to reach them, and the date the policies were approved. Without the date, both pages say Draft |
| `PORT`, `MYLIFE_WORKERS` | Optional; `8000` and `2` |

Schedule two commands on the host: `flask --app app planner-tick` every minute for reminders, and `backup-database` daily. Point the host's health check at `/health`, and an uptime monitor at `/health/ready`, which also checks the database.

Do not host real records before the security review listed in `PHASE_TRACKER.md` is done.

## If something goes wrong

| Problem | Do this |
|---|---|
| App will not start after an update | Go back to the previous code together with `backups/pre-migration-*.db` |
| Records missing after an upgrade | They may be waiting to be claimed. See [accounts](AUTHENTICATION.md) |
| Database file damaged | Restore the newest `auto-*.db` or `server-*.db` as above |
| Database password leaked | Change it at the database provider first, then update `DATABASE_URL` |
| Someone else used an account | Change the password in Settings, which signs out other devices |
