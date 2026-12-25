# Phase tracker

**The brief asks for 10 phases but names only Phase 1.** Phases 2 to 10 below are a proposal built from the audit, for the owner to confirm or change. The older `docs/PHASE_TRACKER.md` on PR 1's branch lists 6 phases; this file replaces it.

Finding IDs are explained in [PRIORITY_ROADMAP.md](PRIORITY_ROADMAP.md).

| Phase | Name | Status | Depends on |
|---|---|---|---|
| 1 | Project audit and stability | **Complete** | None |
| 2 | Demo readiness and PR 1 | **In progress** | Review of the open work branch, rehearsal |
| 3 | Accounts and data ownership (PR 2) | Code written, not merged | Phase 2, security review |
| 4 | Data correctness and validation | **In progress** | Phase 2 |
| 5 | Module depth | Not started | Phase 4 |
| 6 | Interface and accessibility | Not started | Phase 2 |
| 7 | Reminders and notifications | Not started | Phases 3, 4 |
| 8 | Mobile, PWA and offline | Preview exists | Phases 3, 7 |
| 9 | Hosting, backup and security | Not started | Phases 3, 4, 7 |
| 10 | Beta, release and future features | Not started | All |

## Phase 1: Project audit and stability

**Objective:** know exactly what works before changing anything.

- [x] Inspect all branches, both PRs, code, dependencies and history
- [x] Assess all 16 modules
- [x] Run tests, builds and browser checks, and record results
- [x] Record security and stability risks
- [x] Document the PR integration order
- [x] Save the four documents

**Complete when:** another agent can continue without repeating the audit. **Still unverified:** the items listed at the end of PROJECT_AUDIT.md section 4.

## Phase 2: Demo readiness and PR 1

**Objective:** a reliable demo from `main`.

- [x] Fix Daily Routine demo records, with 2 regression tests (`C2`, commit `facca32a51d8e9a945480f23245d2e0dc2f2d386`)
- [x] Add a demo launcher that opens fresh demo data (`C2`, commit `d5d812af9f3dac5d63d627cdf85d738e53326eb1`)
- [x] Sort dashboard priorities (`M1`)
- [x] Add automatic checks, including the Windows, macOS and Linux launchers
- [x] Review and merge PR 1 (`C1`, merge commit `25d4fee6149fffa6404f19967500d917750177f5`)
- [ ] Rehearse on the presenting laptop (`C3`, `C4`)

**Latest results:** `main` 33 backend tests passed; work branch 38 passed. Browser workflow and demo path passed on both.

**Complete when:** a fresh download of `main` runs the demo path twice with no errors and all tests pass. **Remaining:** merge the work branch, then the owner rehearses.

## Phase 3: Accounts and data ownership

**Objective:** each person sees only their own data.

- [ ] Update PR 2 with `main` and resolve the 3 conflicts (`H0`)
- [ ] Make the demo seeder work with accounts
- [ ] Add a finance CSV isolation test
- [ ] Human security review (`H7`)
- [ ] Rehearse the upgrade and `claim-legacy-data` on a copy
- [ ] Merge PR 2

**Complete when:** all CI jobs pass on the merged code and the review has no open high-risk items. **Blockers:** owner decision on continuing authentication work; a reviewer.

## Phase 4: Data correctness and validation

**Objective:** correct dates and totals, and no server errors from bad input.

- [x] Local day for recurring tasks (`H1`, commit `6e8a3afa046db1db4b33ad091eba506dace59102`)
- [ ] Timezone per user (`H1`, after accounts in Phase 3)
- [x] Validation and error handling (`H3`, `M7`, `M8`)
- [ ] One water log (`M2`), no writes on read (`M3`), clean-up (`M6`)

**Complete when:** tests cover midnight IST on a UTC server and every invalid input in the audit returns a clear 400.

## Phase 5: Module depth

**Objective:** less typing and more useful modules (`M10`).

- [ ] Repeating routines, task quick-complete, goal milestones
- [ ] Nutrition totals, study timer, sleep duration, workout repeat
- [ ] Category budgets, recurring transactions, better analytics

**Complete when:** each module has one feature specific to it, with tests.

## Phase 6: Interface and accessibility

**Objective:** easy to use on any screen.

- [ ] Empty states, error states, consistent navigation, favicon (`L1`)
- [ ] Keyboard, contrast and screen reader checks
- [ ] Pagination (`M5`)

**Complete when:** automated accessibility checks pass and a new user can complete core tasks unaided.

## Phase 7: Reminders and notifications

**Objective:** reminders reach the user (`H2`).

- [ ] Browser notifications while open
- [ ] Phone notifications from real reminders
- [ ] Snooze and quiet hours; scheduler for hosting

**Complete when:** delivery is confirmed on a real Android phone and in a browser. **Blocker:** a test device.

## Phase 8: Mobile, PWA and offline

**Objective:** a dependable phone experience.

- [x] Correct default server port (`H5`)
- [ ] HTTPS or a development exception, checked on a device (`H5`)
- [x] Service worker updates (`H4`)
- [ ] Expo upgrade (`H6`)
- [ ] Conflict review and wider offline support (`M4`)

**Complete when:** an APK passes offline and conflict tests on a device, and the PWA installs on Android and iPhone. **Blockers:** devices; an Expo account for cloud builds, or a local Android toolchain.

## Phase 9: Hosting, backup and security

**Objective:** safe to put online.

- [ ] Staging with PostgreSQL, HTTPS, scheduler and monitoring (`H9`)
- [ ] Automatic backups and a tested restore (`H8`)
- [ ] Independent security review and load test

**Complete when:** staging runs for a week and a restore drill succeeds. **Blocker:** a host within the no-paid-services rule.

## Phase 10: Beta, release and future features

**Objective:** a complete product.

- [ ] Small beta group and feedback
- [ ] Privacy policy, terms, licence and support process
- [ ] Low-priority features, one at a time

**Complete when:** beta issues are resolved and the owner approves release.
