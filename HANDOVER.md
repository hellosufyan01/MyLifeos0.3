# Handover

For the next coding agent or developer. Updated 26 December 2026 (IST). **Current phase:** 10, public beta preparation. **Current task:** the hosted trial in `docs/HOSTED_TRIAL.md` runs on Render's free plan with Neon since 26 December 2026, approved and deployed by the owner, with made-up records only. From outside, the database check answered, pages needed a sign-in and registration was closed. The owner reported that a task added on the laptop appears in the phone's browser. Offline use, records kept after the app sleeps, and the installed phone app are untested. The address is not written here on purpose. On 26 December 2026 the owner reported that the service check passed with their real Neon and Gmail accounts, on their own laptop; no one else has seen its output. Backup and restore were added to that check afterwards and have not run on Neon. Never ask for the secrets in chat. Phase 9 (AI) is skipped for now by the owner's decision of 26 December 2026. Phase 2 is merged. Phases 3 to 8 and the preparation part of Phase 10 are in review.

## Repository state

| Item | Value |
|---|---|
| Repository | https://github.com/hellosufyan01/MyLifeos0.3 (public). Do not switch to another MyLifeOS repository |
| Baseline | `main` at `0905f1bf7af0491a6ec298501a5fdaae60b74522`, the merge of PR 4. The one-click demo still works on it |
| Phase 4 branch | `feature/cloud-database`, built on the Phase 3 branch |
| Phase 5 branch | `feature/automation`, built on the Phase 4 branch |
| Phase 6 branch | `feature/interface`, built on the Phase 5 branch |
| Phase 7 branch | `feature/mobile`, built on the Phase 6 branch |
| Phase 8 branch | `feature/offline-sync`, built on the Phase 7 branch |
| Phase 10 branch | `feature/beta-readiness`, built on the Phase 8 branch |
| Leftovers branch | `feature/leftovers`, built on the Phase 10 branch |
| Email branch | `feature/email-verification`, built on the leftovers branch |
| Hosted trial branch | `hosted-trial`, built on the email branch |
| Phase 2 branch | `claude/project-thread-bj6b6y`, from that merge, at `0d4c0047f4e3816a1fd22f274018b835d9ffea20` (PR 3) |
| Phase 3 branch | `feature/accounts-integration`, built on the Phase 2 branch plus PR 2 |
| Latest code commit | `4268502556de8c408e5244ac2e763f7762b992f3`. A documentation commit follows it; run `git log -3` for the exact head |
| Working tree | Clean after commit |

Security detail is deliberately left out of these files because the repository is public; ask the owner for it.

## Pull requests (26 December 2026)

| PR | Branch | State |
|---|---|---|
| [1](https://github.com/hellosufyan01/MyLifeos0.3/pull/1) | `codex/my-life-os-03` to `main` | **Merged** with a merge commit |
| [2](https://github.com/hellosufyan01/MyLifeos0.3/pull/2) | `feature/auth-ownership` at `a6ad4ec80db2736dd423680c7ec1947cdeef05c7` | Open, unchanged, conflicts. Still targets `codex/my-life-os-03`, so do not delete that branch before retargeting PR 2 to `main` |
| [3](https://github.com/hellosufyan01/MyLifeos0.3/pull/3) | `claude/project-thread-bj6b6y` to `main` | **Merged** with a merge commit |
| [4](https://github.com/hellosufyan01/MyLifeos0.3/pull/4) | `feature/accounts-integration` to `main` | **Merged** with a merge commit on 26 December 2026, approved by the owner. Contains PR 2. On the merged `main`, the account, app and ownership tests and the demo path passed |
| [5](https://github.com/hellosufyan01/MyLifeos0.3/pull/5) | `feature/cloud-database` to `main` | Open for review. Next to merge |
| [11](https://github.com/hellosufyan01/MyLifeos0.3/pull/11) | `feature/leftovers` to `feature/beta-readiness` | Open for review. Merge after PR 10 |
| [12](https://github.com/hellosufyan01/MyLifeos0.3/pull/12) | `feature/email-verification` to `feature/leftovers` | Open for review. Merge after PR 11 |
| [14](https://github.com/hellosufyan01/MyLifeos0.3/pull/14) | `hosted-trial` to `feature/email-verification` | Open for review. Merge after PR 12 |
| [13](https://github.com/hellosufyan01/MyLifeos0.3/pull/13) | `fix/windows-protection` to `main` | **Merged** with a merge commit on 26 December 2026, approved by the owner after it worked on their laptop. `main` was then merged into PR 4 and carried up to PR 14; only the workflow, README, launchers, `requirements.txt` and `start.py` changed there |
| [10](https://github.com/hellosufyan01/MyLifeos0.3/pull/10) | `feature/beta-readiness` to `feature/offline-sync` | Open for review. Merge after PR 9 |
| [9](https://github.com/hellosufyan01/MyLifeos0.3/pull/9) | `feature/offline-sync` to `feature/mobile` | Open for review. Merge after PR 8 |
| [8](https://github.com/hellosufyan01/MyLifeos0.3/pull/8) | `feature/mobile` to `feature/interface` | Open for review. Merge after PR 7 |
| [7](https://github.com/hellosufyan01/MyLifeos0.3/pull/7) | `feature/interface` to `feature/automation` | Open for review. Merge after PR 6 |
| [6](https://github.com/hellosufyan01/MyLifeos0.3/pull/6) | `feature/automation` to `feature/cloud-database` | Open for review. Merge after PR 5 |

The merge order is in PROJECT_AUDIT.md section 7.

## Files inspected

`app.py`, `planner.py`, `launcher.py`, `wsgi.py`, launch scripts, all templates, application JavaScript, service worker and manifest, all mobile screens and libraries, tests, demo seeder, CI workflow, all documents, and on PR 2 `auth.py`, `ownership.py`, `transfer.py`. Not reviewed line by line: `package-lock.json`, `chart.umd.min.js`, CSS, icons.

## Tests

| Check | Result |
|---|---|
| `main` after the merge, backend | **33 passed**, 0 failed, 0 skipped |
| Hosted trial branch | 20 email and service-check tests on SQLite and PostgreSQL 16 passed, including backup and restore. Deployed by the owner as a trial |
| All branches, after an independent review of the sign-in work | Findings fixed on PR 4, PR 12 and PR 14. On `hosted-trial`, 193 backend tests ran on SQLite and on PostgreSQL 16 with no failures (a few are skipped on each), 25 mobile tests, 8 two-device tests, and the browser, offline, email and demo checks passed. The proxy setting on Render still needs one measurement (docs/HOSTED_TRIAL.md). No critical or high finding. The review was done by an AI, not by a person, and its detail is kept outside this repository |
| Email branch | **180 backend** tests on SQLite (1 skipped, needs PostgreSQL), 24 mobile tests, all browser checks, the demo path, and a confirmation email delivered over an encrypted connection to a local mail server passed. The service check passed on PostgreSQL 16. Not run with real Neon or Gmail |
| Leftovers branch | **164 backend**, 23 mobile and 8 two-device tests, all browser checks and the demo path passed |
| Phase 10 branch, SQLite | **158 passed**, all browser checks and the demo path passed |
| Phase 10 branch, 20 simulated people, SQLite and PostgreSQL 16 | 1,200 requests each, no errors |
| Phase 8 branch, SQLite | **148 passed**, browser and demo path passed |
| Phase 8 branch, website offline with two browsers | Passed, server stopped and replies lost on purpose |
| Phase 8 branch, mobile | **21 tests**, 8 two-device tests against the real server, type check and Android bundle passed. No real device |
| Phase 7 branch, mobile | **18 tests**, type check and Android bundle passed. No real device |
| Phase 6 branch, SQLite, browser and accessibility | **137 passed**, browser passed, no accessibility problems |
| Phase 5 branch, SQLite | **137 passed** |
| Phase 5 branch, new automation tests on PostgreSQL 16 | **11 passed** |
| Phase 4 branch, SQLite | **126 passed** |
| Phase 4 branch, new copy tests on PostgreSQL 16 | **11 passed** |
| Phase 3 branch, SQLite | **115 passed** (40 app, 38 auth, 35 ownership, 2 migration) |
| Phase 3 branch, PostgreSQL 16 | **110 passed**, 3 skipped |
| Phase 3 branch, upgrade from `main` | 83 rows kept on SQLite and PostgreSQL |
| Phase 3 branch, mobile | 9 tests and type check passed |
| Phase 2 branch, backend | **40 passed**, 0 failed, 0 skipped |
| `main` and work branch, 13-step demo path in a browser | Passed |
| Work branch, one-click demo launcher on Linux | Passed |
| Demo generator | 28 routines, 1,095 minutes over 7 days; rupee amounts; every record passes the app's own checks |
| PR 2 backend, SQLite | 94 passed |
| PR 2 backend, PostgreSQL 16 | 91 passed, 3 skipped |
| Browser workflows, both | Passed |
| Mobile type check, both | Passed |
| PR 2 mobile tests | 8 passed |
| PR 2 Android export and project generation | Passed |
| Startup check | PR 1 passed; PR 2 needs Windows, passed in CI |

## Run it safely

```sh
git switch main && git pull
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -B -m unittest discover -s tests -v
sh launch.sh --demo
```

- Always set `MYLIFE_DATABASE` to a disposable file and leave `DATABASE_URL` unset. The app changes the schema of any database it starts with.
- `tests/browser_check.py` needs `pip install playwright` and Google Chrome.
- Mobile: `cd mobile && npm ci && npm run typecheck`; on the Phase 3 branch also `npm test` (Node 22).

## Blockers

1. Owner review of PR 5 to PR 12, in order.
2. No physical Android or iPhone, or host, has been available for testing. Neon and Gmail were tested only by the owner, through the service check.

## Next steps

2. The owner decides on merging PR 5 to PR 12 and PR 14, in order. A person with security experience should still review the app before a public launch with real data. PR 2 is contained in PR 4 and can be closed when the owner agrees.
3. Finish the hosted trial checklist with the owner: offline use, and records kept after it sleeps.
4. Phase 4: the owner runs the service check again, which now also tests backup and restore on Neon.
6. Phase 6 remainder: test with a screen reader.
7. Phase 7 remainder: try the app on a real Android phone.
8. Phase 8 remainder: try offline use on a real phone.
9. Phase 10: work through `docs/BETA_AND_RELEASE.md`. It needs the owner for merging, hosting, policy text and testers.
10. Phase 9 is deferred. Do not start it until the owner asks.

## Rules

Do not rebuild the app, delete features, merge without approval, touch real data, use paid services, commit secrets, or claim untested behavior.
