# Phase tracker

Follows the owner's master development instructions of 26 December 2026, which replace the earlier proposed phases. Finding IDs such as `H1` are explained in [PRIORITY_ROADMAP.md](PRIORITY_ROADMAP.md).

Completion is the share of listed tasks that are done and tested. It is not an estimate of remaining time.

| Phase | Name | Status | Completion | Pull request |
|---|---|---|---|---|
| 1 | Project audit and stability | **Complete** | 100% (5 of 5) | [1](https://github.com/hellosufyan01/MyLifeos0.3/pull/1) merged |
| 2 | College demo readiness | **Merged** | 92% (11 of 12) | [3](https://github.com/hellosufyan01/MyLifeos0.3/pull/3) merged |
| 3 | Authentication and security | **Merged** | 92% (11 of 12) | [4](https://github.com/hellosufyan01/MyLifeos0.3/pull/4) merged on 26 December 2026; it includes [2](https://github.com/hellosufyan01/MyLifeos0.3/pull/2), which stays open and unchanged |
| 4 | Database and cloud backend | **Merged** | 80% (8 of 10) | [5](https://github.com/hellosufyan01/MyLifeos0.3/pull/5) merged on 26 December 2026 |
| 5 | Automation and less manual work | **Merged** | 100% (12 of 12) | [6](https://github.com/hellosufyan01/MyLifeos0.3/pull/6) merged on 26 December 2026 |
| 6 | Smart UI, UX and dashboard | **Merged** | 88% (7 of 8) | [7](https://github.com/hellosufyan01/MyLifeos0.3/pull/7) merged on 26 December 2026 |
| 7 | Mobile application and notifications | **Merged** | 67% (6 of 9) | [8](https://github.com/hellosufyan01/MyLifeos0.3/pull/8) merged on 26 December 2026 |
| 8 | Offline use and synchronization | **Merged** | 86% (6 of 7) | [9](https://github.com/hellosufyan01/MyLifeos0.3/pull/9) merged on 26 December 2026 |
| 9 | AI personal assistant | Deferred by the owner | 0% (0 of 5) | None yet |
| 10 | Public beta and product launch | **In progress** | 67% (8 of 12) | [10](https://github.com/hellosufyan01/MyLifeos0.3/pull/10) merged on 26 December 2026 |

## Phase 1: Project audit and stability

**Objective:** know what works, and fix what is safe to fix.

- [x] Audit branches, PRs, architecture and all 16 modules
- [x] Check dependencies and run existing tests
- [x] Record security and stability risks
- [x] Create the four project documents
- [x] Fix safe issues found (`C2`, `H1`, `H3`, `H4`, `M1`, `M7`, `M8`)

**Branch and commit:** `main` at `25d4fee6149fffa6404f19967500d917750177f5`

**Complete when:** findings are documented and another agent can continue.

## Phase 2: College demo readiness

**Objective:** a polished, repeatable demo from the real application.

- [x] Fix Daily Routine demo durations
- [x] Verify the demo database generator
- [x] Realistic sample data in rupees
- [x] One-click demo with fresh data on its own port
- [x] One-tap completion, readable dates and amounts, summary cards, clearer empty states
- [x] Check all major modules in a browser with demo data
- [x] Verify the Windows launcher in GitHub Actions
- [x] Verify a fresh installation on Linux
- [x] Verify the launcher on macOS in GitHub Actions
- [x] Merge PR 3 (approved by the owner)
- [x] Demo opened on the owner's Windows laptop (reported by the owner, PR 13, merged)
- [ ] Full rehearsal on the presenting laptop (owner)

**Issues found and fixed:** 0-minute routines, demo data out of date after a day, wrong mobile port, Unix line endings in Windows launchers, recurring tasks late in India, unclear errors, stale styles.

**Tests and results:** 40 backend tests passed, 0 failed, 0 skipped. Browser workflow and 13-step demo path passed.

**Branch and commit:** `claude/project-thread-bj6b6y` at `0d4c0047f4e3816a1fd22f274018b835d9ffea20`

**Blockers:** only the rehearsal on the presenting laptop is left.

**Complete when:** PR 3 is merged and the demo runs twice without errors on the presenting laptop.

## Phase 3: Authentication and security

**Objective:** each person signs in and sees only their own data.

- [x] Bring PR 2 up to date with `main` and PR 3
- [x] Registration, login, sessions and password reset
- [x] Ownership on every table and route
- [x] CSRF protection and rate limits
- [x] Demo generator and launcher work with accounts
- [x] Password change on web and mobile
- [x] Account deletion on web and mobile
- [x] Multi-user isolation tests on SQLite and PostgreSQL
- [x] Email confirmation for new accounts (PR 12)
- [x] Send a real email from the owner's Gmail account (reported by the owner)
- [ ] Independent human security review
- [x] Merge (owner)

**Issues found and fixed:** demo generator failed with accounts; the demo would have signed out a personal copy; deleted account ids could be reused; oversized numbers gave a server error on PostgreSQL.

**Tests and results:** 115 backend tests passed on SQLite. On PostgreSQL 16, 110 passed and 3 were skipped. Upgrade from `main` kept all 83 test rows on both. Browser workflow, 13-step demo path, demo launcher, 9 mobile tests and the mobile type check passed.

**Branch and commit:** `feature/accounts-integration` at `f8db1f9db8a89ecda5067bfc449320fa042632c6`

**Blockers:** a review by a person with security experience before a public launch with real data.

**Complete when:** isolation tests pass for every route and the review has no open high-risk item.

## Phase 4: Database and cloud backend

**Objective:** reliable cloud storage, with SQLite kept for local use.

- [x] SQLite to PostgreSQL migration tool, with every value compared
- [x] Whole-database backup command
- [x] Automatic daily copy for a personal install
- [x] Restore drill on SQLite and PostgreSQL
- [x] Deployment configuration (container, health check, settings)
- [x] Recovery guide
- [x] One-click check of Neon and email settings that saves no secrets (PR 12)
- [x] Run that check on the owner's Neon account (reported by the owner)
- [ ] Backup and restore on Neon (added to the check in PR 14)
- [ ] Scheduled backups on a real host

**Issues found and fixed:** the automatic copy first stopped the launcher from starting; found by the startup check.

**Tests and results:** 126 backend tests passed on SQLite. The 11 new copy and restore tests also passed on PostgreSQL 16. A made-up database was moved to PostgreSQL and served by Gunicorn with 2 workers.

**Branch and commit:** `feature/cloud-database` at `ead72871f46b44ae171e2490650d0439b8f1b977`

**Blockers:** the owner finishes the hosted trial checklist.

**Complete when:** a disposable cloud database passes migration, backup and restore tests.

## Phase 5: Automation and less manual work

**Objective:** far less repeated typing.

- [x] Recurring tasks
- [x] One-tap habit check-in
- [x] One-tap completion for tasks, study and routine
- [x] Reusable routine templates
- [x] Templates added by themselves on chosen weekdays
- [x] Quick water and expense entry, with one-tap repeats
- [x] Daily and weekly reports
- [x] Suggestions from simple rules
- [x] Earlier entries offered while typing
- [x] Bulk actions
- [x] Automatic goal progress, counted from ticked milestones (PR 11)
- [x] Reminders that stay quiet once the water target or all habits are done (PR 11)

**Issues found and fixed:** water was kept in two places with different totals (`M2`); buttons named action broke form submission, found by the browser check.

**Tests and results:** 137 backend tests passed on SQLite, and the 11 new automation tests also on PostgreSQL 16. Browser workflow and 13-step demo path passed.

**Branch and commit:** `feature/automation` at `1a4106c7dd7b2eef59c42b8903c1b5fdb2c4b05d`

**Complete when:** common daily entries take one or two taps.

## Phase 6: Smart UI, UX and dashboard

**Objective:** a consistent, accessible interface.

- [x] Dark and light themes
- [x] Simpler navigation: grouped menu, and a tab bar on phones
- [x] Quick actions on the dashboard and an Add menu everywhere
- [x] Choose dashboard widgets
- [x] Automated accessibility checks on 13 pages in both themes
- [x] Dashboard ordering (PR 11)
- [x] Loading and saving states (PR 11)
- [ ] Test with a screen reader

**Issues found and fixed:** low contrast on finished records, a calendar that could not be scrolled by keyboard, and unlabelled filters.

**Tests and results:** 137 backend tests passed on SQLite. The browser workflow passed, including accessibility checks (axe, WCAG 2.1 AA rules) with no problems left. The 13-step demo path passed.

**Branch and commit:** `feature/interface` at `ea939192c165771448b2ce7a41b521e623735d3b`

**Complete when:** automated accessibility checks pass and main tasks work at phone and desktop widths.

## Phase 7: Mobile application and notifications

**Objective:** a working Android and iOS experience.

- [x] Preview screens for tasks, records, planner, calendar and settings
- [x] Mobile sign-in, secure tokens, password change and account deletion
- [x] Tab navigation
- [x] Phone notifications from planner reminders
- [x] Preferences: quiet hours, categories, hidden titles
- [x] Android test build, checked in an emulator (PR 16)
- [ ] Android app on a real phone
- [ ] iPhone web app test
- [ ] Push notifications from the server (needs an Expo account)

**Issues found and fixed:** a slow answer from a previous server could replace the current message; reminder titles would have stayed on the phone after signing out.

**Tests and results:** 18 mobile tests (9 new), type check and Android bundle passed. The screens were also opened in a desktop browser with stand-ins for phone storage and notifications.

**Branch and commit:** `feature/mobile` at `545b43836f2fec0b2277febf688c99a440a20d05`

**Blockers:** physical devices, and an Expo account for cloud builds.

**Complete when:** an Android build and the iPhone web app are checked on real devices.

## Phase 8: Offline use and synchronization

**Objective:** work offline without losing or duplicating changes.

- [x] Mobile cache and change queue
- [x] Repeated submissions are not duplicated
- [x] Edits from two devices combined, with a choice when both changed the same field
- [x] Adding and changing records offline on the web
- [x] Encrypted cache on the phone
- [x] Reconnection tests with two devices, a stopped server and lost replies
- [ ] Try it on a real phone

**Issues found and fixed:** a lost reply could make the website save a record twice; an automatic refresh could cancel a page the person was opening; an old edit could reach a new record that reused the same id.

**Tests and results:** 148 backend tests passed on SQLite (11 new). 21 mobile tests, plus 8 two-device tests against the real server, passed. The website check with two browsers passed with the server stopped and replies lost on purpose.

**Branch and commit:** `feature/offline-sync` at `6e9c351644d37c82129d5beb8b283932ecb51acb`

**Blockers:** a physical phone.

**Complete when:** reconnection tests pass with two devices changing the same data.

## Phase 9: AI personal assistant

**Objective:** optional help that the core app never depends on.

- [ ] Consent and privacy controls
- [ ] Ask MyLifeOS chat
- [ ] Natural-language tasks with confirmation
- [ ] Daily plan and weekly report
- [ ] Finance, habit and goal suggestions

**Blockers:** the owner chooses a provider and key.

**Complete when:** everything still works with AI off, and nothing private is sent without consent.

## Phase 10: Public beta and product launch

**Objective:** safe for real users.

- [x] Dependency, account isolation and abuse protection checks
- [x] Independent AI review of the sign-in work, findings fixed
- [ ] Security review by a person
- [x] Draft privacy policy and terms
- [ ] Privacy policy and terms approved by the owner
- [x] Health check, error log and request limits
- [x] Performance test
- [x] Beta plan and release guide
- [x] Prepare the hosted trial (PR 14)
- [x] Hosted trial running on Render with Neon (deployed by the owner)
- [ ] Hosted trial checklist finished, and a restore from it
- [ ] Beta test with real people, and fixes

**Issues found and fixed:** a hosted copy with several processes could fail to start on a new SQLite database; a year of records made pages of over 1 MB; unexpected errors showed a bare page without a reference.

**Tests and results:** On `hosted-trial`, after the review fixes: 193 backend tests ran on SQLite and on PostgreSQL 16 with no failures, 25 mobile tests, 8 two-device tests, and the browser, offline, email and demo checks passed. Earlier: 158 backend tests passed on SQLite (10 new). 20 simulated people making 1,200 requests on two worker processes had no errors or mixed records: half of the pages took under 0.1 s and 95% under 0.26 s, on SQLite and on PostgreSQL 16.

**Branch and commit:** `feature/beta-readiness` at `521f31252ca5649afbeadd541f9bfaa8518f9db4`

**Blockers:** review by a person, approved policy text, and beta testers.

**Complete when:** critical security and reliability requirements are met and the owner approves launch.
