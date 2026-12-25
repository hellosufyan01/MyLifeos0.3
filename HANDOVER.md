# Handover

For the next coding agent or developer. Updated 26 December 2026 (IST) after the first Phase 2 fix.

## Repository state

| Item | Value |
|---|---|
| Repository | https://github.com/hellosufyan01/MyLifeos0.3 (public). Do not switch to another MyLifeOS repository |
| Baseline | `main` at `25d4fee6149fffa6404f19967500d917750177f5`, the merge of PR 1. This is the college demo version |
| Active work branch | `claude/project-thread-bj6b6y`, from that merge |
| Latest code commit | `6e8a3afa046db1db4b33ad091eba506dace59102`. A documentation commit follows it; run `git log -3` for the exact head |
| Working tree | Clean after commit |

Security detail is deliberately left out of these files because the repository is public; ask the owner for it.

## Pull requests (26 December 2026)

| PR | Branch | State |
|---|---|---|
| [1](https://github.com/hellosufyan01/MyLifeos0.3/pull/1) | `codex/my-life-os-03` to `main` | **Merged** with a merge commit |
| [2](https://github.com/hellosufyan01/MyLifeos0.3/pull/2) | `feature/auth-ownership` at `a6ad4ec80db2736dd423680c7ec1947cdeef05c7` | Open, unchanged, conflicts. Still targets `codex/my-life-os-03`, so do not delete that branch before retargeting PR 2 to `main` |
| Work branch | `claude/project-thread-bj6b6y` to `main` | Open for review; see the repository's pull request list |

The merge order is in PROJECT_AUDIT.md section 7.

## Files inspected

`app.py`, `planner.py`, `launcher.py`, `wsgi.py`, launch scripts, all templates, application JavaScript, service worker and manifest, all mobile screens and libraries, tests, demo seeder, CI workflow, all documents, and on PR 2 `auth.py`, `ownership.py`, `transfer.py`. Not reviewed line by line: `package-lock.json`, `chart.umd.min.js`, CSS, icons.

## Tests

| Check | Result |
|---|---|
| `main` after the merge, backend | **33 passed**, 0 failed, 0 skipped |
| Work branch, backend | **38 passed**, 0 failed, 0 skipped |
| `main` and work branch, 13-step demo path in a browser | Passed |
| Work branch, one-click demo launcher on Linux | Passed |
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
git switch main && git pull
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -B -m unittest discover -s tests -v
sh launch.sh --demo
```

- Always set `MYLIFE_DATABASE` to a disposable file and leave `DATABASE_URL` unset. The app changes the schema of any database it starts with.
- `tests/browser_check.py` needs `pip install playwright` and Google Chrome.
- Mobile: `cd mobile && npm ci && npm run typecheck`; on PR 2 also `npm test` (Node 22).

## Blockers

1. Owner review of the open work branch.
2. Owner confirmation of the proposed Phases 2 to 10.
3. Owner decision on continuing authentication work (see "Earlier restriction" in the audit).
4. No physical Android or iPhone, SMTP account, Neon database or host has been available for testing.

## Next steps

1. Merge the work branch after the owner's review, then rerun the tests on `main`.
2. Phase 3: on a new branch from `feature/auth-ownership`, merge `main`, keep the later fixes, restore the `tempfile` import, and make the demo seeder and launcher work with an account. Leave PR 2's own branch unchanged until the result passes every check.
3. Get a human security review before merging any authentication change.
4. Phase 4 remainder: one water log (`M2`), no writes on page reads (`M3`), operation id clean-up (`M6`).
5. Phase 5: module depth, starting with repeating routines.

## Rules

Do not rebuild the app, delete features, merge without approval, touch real data, use paid services, commit secrets, or claim untested behavior.
