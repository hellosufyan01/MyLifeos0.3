# Beta and release

**Status: not ready for the public.** The checklist shows what is left. Only the owner approves a launch.

## Before anyone else signs in

- [ ] Pull requests 4 onwards are merged, after a person has reviewed the security of sign-in and ownership
- [ ] The owner has read and corrected `/privacy` and `/terms`, ideally with legal advice, and set `MYLIFE_POLICY_DATE`
- [ ] `MYLIFE_OPERATOR` and `MYLIFE_CONTACT` are set
- [ ] Hosted copy works with HTTPS and a PostgreSQL database
- [ ] A backup from the hosted copy has been restored into an empty database and checked
- [ ] Password reset email arrives
- [ ] An uptime monitor watches `/health/ready`, and someone receives its alerts
- [ ] The phone app has been tried on a real Android phone, including reminders and offline use

## Private beta

1. Start with 3 to 5 people you know. Keep `MYLIFE_ALLOW_REGISTRATION=0` except while they create accounts.
2. Tell them it is a test, that they should keep their own copy of anything important, and how to report problems.
3. Ask each person to do these tasks without help:

| Task | Watch for |
|---|---|
| Create an account and sign in on a phone and a laptop | Confusion, failed sign-in |
| Add a task, an expense and a habit, then check in the habit | Too many steps |
| Save a routine template and use it the next day | Whether it is found |
| Turn off the connection, add a record, reconnect | Missing or repeated records |
| Edit the same record on both devices | Whether the choice is clear |
| Download a backup, then delete one record | Trust in the result |

4. After a week, ask what they stopped using and why.
5. Fix lost data, wrong totals and access problems before adding anything new.

**Problem report:** what you did, what you expected, what happened, the reference shown on the page, device and browser. Leave out private records.

## Watching a hosted copy

The app writes to its normal output, which hosts collect. Each line has a reference, the type of page and the account number, never record contents or email addresses.

| Line | Meaning | Do |
|---|---|---|
| `Request failed` | An unexpected error. The person saw the same reference | Fix it, starting with the last file and line shown |
| `Slow request` | Over 2 seconds | Look for the same page repeating |
| `Request limit reached` | An account sent over 600 changes a minute or 30 exports an hour | Usually a stuck device. Check that account |
| `Database check failed` | `/health/ready` returned 503 | Check the database provider |
| `Planner processing failed` | Reminders were not created | Run `flask --app app planner-tick` and read the error |

Limits are counted by each worker process, so the real limit is higher with several workers. Sign-in limits are stricter and shared.

## Release

1. All checks on GitHub pass on the exact commit.
2. Back up the database and keep the file.
3. Try the new version on a copy of the database first.
4. Deploy, then run `python tests/hosted_check.py URL` against a demo copy, never against real accounts.
5. Sign in, open the dashboard and check `/health/ready`.
6. Write what changed in the GitHub release.

**Go back:** deploy the previous commit. If the new version changed the database structure, restore the backup from step 2 into an empty database as well. Records added since then are lost, so act quickly.

## Known limits

- Accounts work without a confirmed email address while the server has no email set up.
- Expo SDK 54 has published warnings in its build tools and link handling that are only fixed in newer major versions. Plan an SDK upgrade before a store release.
- Push notifications, iPhone and app store builds are untested.
