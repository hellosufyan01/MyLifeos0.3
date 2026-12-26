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

## Check the database and email first

Double-click `Check_My_Services.bat` (or run `sh launch.sh --check`) on your own computer. It asks for the Neon connection string and the Gmail app password without showing them, and saves neither. It runs the app in a temporary schema with a made-up account, backs it up, restores the backup into a second temporary schema, removes both, and sends one test email from the address to itself. Existing tables are not read or changed.

**If Windows blocks it** (Smart App Control), leave that protection on and run the check in the browser with [GitHub Codespaces](https://docs.github.com/en/codespaces/developing-in-a-codespace/creating-a-codespace-for-a-repository): open this repository on GitHub, choose the branch, then **Code**, **Codespaces**, **Create codespace**. In its terminal run `sh launch.sh --check`. Delete the codespace afterwards. Smart App Control also blocks the PostgreSQL driver's unsigned files, so running the check another way on that computer would not help.

- **Neon:** in the Neon console choose Connect, then copy the connection string with the password shown. The pooled address suits the running app; the check switches to the direct one by itself.
- **Gmail:** use an [app password](https://support.google.com/mail/answer/185833), never the normal password. It needs 2-Step Verification, and Google cancels it when the account password changes. Set `MYLIFE_SMTP_HOST=smtp.gmail.com`, and the same address for `MYLIFE_SMTP_USER` and `MYLIFE_SMTP_FROM`. If the check says only port 465 works, also set `MYLIFE_SMTP_PORT=465`. Some hosts block both mail ports, so run the check there before choosing one.

When both checks pass, enter the values only in the hosting service's own secret settings. Never put them in this repository, a chat or a screenshot.

## Hosting

`Dockerfile` runs the app with Gunicorn as a normal user. It works on hosts that accept a container. It contains no records or secrets.

| Setting | Value |
|---|---|
| `DATABASE_URL` | The PostgreSQL address, as a host secret |
| `MYLIFE_TRUSTED_PROXIES` | `1` on many hosts. On Render it is `3`, read from the "Proxy check" line in the trial's log on 26 December 2026 |
| `MYLIFE_BASE_URL` | The public `https://` address |
| `MYLIFE_SMTP_HOST`, `_USER`, `_PASSWORD`, `_FROM` | The sending account, as host secrets |
| `MYLIFE_ALLOW_REGISTRATION` | `0` until the app is ready for other people |
| `MYLIFE_OPERATOR`, `MYLIFE_CONTACT`, `MYLIFE_POLICY_DATE` | Who runs the service, how to reach them, and the date the policies were approved. Without the date, both pages say Draft |
| `PORT`, `MYLIFE_WORKERS` | Optional; `8000` and `2` |

For a first trial, see [hosted trial](HOSTED_TRIAL.md).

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
