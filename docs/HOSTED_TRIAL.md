# Hosted trial

A copy of the app on the internet, with **made-up records only**. It proves that the app works on a real host with Neon. It needs the owner's approval, and is not a launch.

`render.yaml` describes the trial on [Render's free plan](https://render.com/docs/free), checked on 26 December 2026:

| Limit | Effect |
|---|---|
| Sleeps after 15 minutes without visitors | The next visit takes about a minute |
| Ports 25, 465 and 587 are blocked | **No email from Gmail.** Email confirmation and password reset by email stay off |
| No shell or scheduled commands | Reminders are created only while someone uses the app |
| Render says not to use it for production | Move to a paid plan or another host before real people rely on it |

## Start it

1. In Neon, create a separate project or an empty database for the trial. Note its region: `render.yaml` uses Singapore, and another region makes pages slower.
2. Open [this Render link](https://render.com/deploy?repo=https://github.com/hellosufyan01/MyLifeos0.3/tree/hosted-trial) and sign in.
3. Paste the Neon connection string into the `DATABASE_URL` box on Render's own page, and nowhere else.
4. Start the deploy, then open the address Render shows.
5. Create your trial account. Then set `MYLIFE_ALLOW_REGISTRATION` to `0` under Environment, so nobody else can register. `MYLIFE_MAX_ACCOUNTS` stops registration at 20 accounts by itself. If that setting is missing, the service was not made from `render.yaml`: delete it and start again from the link.

To update the trial later, press **Manual Deploy** and choose the latest commit.

## Check it

- [x] `/health/ready` answers, pages need a sign-in, and registration is closed (26 December 2026)
- [x] Sign in on a phone and a laptop, add a task on one and see it on the other (reported by the owner, phone browser, 26 December 2026)
- [x] Install it from the phone's browser menu (seen in the owner's screenshot, 26 December 2026)
- [x] Turn off the connection, add a record, reconnect (reported by the owner, phone browser, 26 December 2026)
- [ ] Leave it for 20 minutes, then open it again: the records are still there
- [x] (3 on Render, 26 December 2026) Open the site from a phone on mobile data, then look in the Render log for "Proxy check". If the number of proxies is not the value of `MYLIFE_TRUSTED_PROXIES`, change the setting to it. With a wrong value, visitors share one sign-in limit, or can avoid it

## Stop it

Delete the service in Render and the trial project in Neon.

## Email on a host

The app sends email over SMTP, which needs a host that allows port 587 or 465. Render does on its paid plans. The other way is an email service with a web API, which would need a small addition to the app and an account with that service.
