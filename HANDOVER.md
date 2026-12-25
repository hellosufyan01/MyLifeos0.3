# Handover

For the next coding agent or developer. Updated 26 December 2026 (IST) after the first Phase 2 fix.

## Repository state

| Item | Value |
|---|---|
| Repository | https://github.com/hellosufyan01/MyLifeos0.3 (public). Do not switch to another MyLifeOS repository |
| Active branch | `codex/my-life-os-03` (PR 1). These documents now live here |
| Latest code commit | `facca32a51d8e9a945480f23245d2e0dc2f2d386`, "Fix demo routine records that showed 0 minutes". Documentation commits follow it; run `git log -3` for the exact head |
| Previous head | `43e7b654249f248029dfb35c4d70d53317ae2701` |
| Working tree | Clean after commit |
| Files changed since the previous head | `tools/seed_demo_database.py`, `tests/test_app.py`; added `PROJECT_AUDIT.md`, `PRIORITY_ROADMAP.md`, `PHASE_TRACKER.md`, `HANDOVER.md`; a pointer added to `docs/HANDOVER.md` and `docs/PHASE_TRACKER.md` |

**The application is not on `main` yet.** It is on this branch. Security detail is deliberately left out of these files because the repository is public; ask the owner for it.

## Open PRs (26 December 2026)

| PR | Branch to base | Head | State |
|---|---|---|---|
| [1](https://github.com/hellosufyan01/MyLifeos0.3/pull/1) | `codex/my-life-os-03` to `main` | `facca32a51d8e9a945480f23245d2e0dc2f2d386` plus documentation | Open, awaiting owner approval, no CI |
| [2](https://github.com/hellosufyan01/MyLifeos0.3/pull/2) | `feature/auth-ownership` to `codex/my-life-os-03` | `a6ad4ec80db2736dd423680c7ec1947cdeef05c7` | Open, **conflicts**, 7 of 7 CI jobs pass |

Neither was merged. PR 2 was not modified. The merge order is in PROJECT_AUDIT.md section 7.

## Files inspected

`app.py`, `planner.py`, `launcher.py`, `wsgi.py`, launch scripts, all templates, application JavaScript, service worker and manifest, all mobile screens and libraries, tests, demo seeder, CI workflow, all documents, and on PR 2 `auth.py`, `ownership.py`, `transfer.py`. Not reviewed line by line: `package-lock.json`, `chart.umd.min.js`, CSS, icons.

## Tests

| Check | Result |
|---|---|
| PR 1 backend, after the fix | **33 passed**, 0 failed, 0 skipped |
| Demo generator | 28 routines, 1,095 minutes over 7 days; edit and save works in the browser; other modules' demo data unchanged |
| PR 2 backend, SQLite | 94 passed |
| PR 2 backend, PostgreSQL 16 | 91 passed, 3 skipped |
| Browser workflows, both | Passed |
| Mobile type check, both | Passed |
| PR 2 mobile tests | 8 passed |
| PR 2 Android export and project generation | Passed |
| Startup check | PR 1 passed; PR 2 needs Windows, passed in CI |
| Trial merge of both, before the fix | 97 run, 96 passed, 1 failed (demo seeder), after resolving conflicts and one missing import. Not repeated since |

## Run it safely

```sh
git fetch origin codex/my-life-os-03 feature/auth-ownership
git worktree add ../pr1 origin/codex/my-life-os-03
cd ../pr1
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -B -m unittest discover -s tests -v
.venv/bin/python -B tools/seed_demo_database.py --database demo-data/demo.db
MYLIFE_DATABASE="$PWD/demo-data/demo.db" .venv/bin/python launcher.py
```

- Always set `MYLIFE_DATABASE` to a disposable file and leave `DATABASE_URL` unset. The app changes the schema of any database it starts with.
- `tests/browser_check.py` needs `pip install playwright` and Google Chrome.
- Mobile: `cd mobile && npm ci && npm run typecheck`; on PR 2 also `npm test` (Node 22).

## Blockers

1. Owner approval to merge PR 1, then PR 2.
2. Owner confirmation of the proposed Phases 2 to 10.
3. Owner decision on continuing authentication work (see "Earlier restriction" in the audit).
4. No physical Android or iPhone, SMTP account, Neon database or host has been available for testing.

## Next steps

1. Ask the owner to review the demo and approve PR 1. **Do not start PR 2 until told to.**
2. Add a demo launcher that seeds a dated file and opens it without clearing `MYLIFE_DATABASE`.
3. Sort dashboard priorities by priority, then due date, with a test.
4. Copy `.github/workflows/tests.yml` from PR 2 without the jobs that need PR 2 files (`upgrade`, mobile `npm test`, the `allowBackup` check).
5. When approved, merge PR 1 with a merge commit, not a squash.
6. Continue with Phase 3 in PHASE_TRACKER.md.

## Rules

Do not rebuild the app, delete features, merge without approval, touch real data, use paid services, commit secrets, or claim untested behavior.
