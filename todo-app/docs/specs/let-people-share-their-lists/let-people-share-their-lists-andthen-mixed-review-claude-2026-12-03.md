# Mixed Review: Let people share their lists

**Review mode**: mixed
**Resolved chain**: code, gap, security, outcome
**Target**: plan docs/specs/let-people-share-their-lists/plan.json
**Revision**: ee4116a
**Remediated**: fixes applied after this verdict – see `## Remediation Status`

## Executive Summary

**Overall readiness: PASS** - code PASS, gap PASS, security PASS, outcome PASS

The feature does what the PRD asks. Every changing route refuses a recipient, every read route lets one in through the single `get_list_access` helper, owner-controlled text is autoescaped in recipient views, and both personas complete every user story end to end over HTTP. No CRITICAL or HIGH finding survived. The evidenced failure pattern is a **test contract weaker than the code**: in eight places a mutation that breaks a requirement still passes all 118 tests (Findings 1, 2, 3, 5, 6, 7, 8, plus the order guard). The code is correct today, but these properties have no regression guard. The one security defect is the pre-existing unvalidated list `color`, which sharing now renders into another user's view (Finding 20).

Scope: all four stories S01–S04 of the plan, `main...ee4116a`. Intent Context: docs/PRODUCT.md, docs/specs/let-people-share-their-lists/prd.md, plan.json sharedDecisions, FIS s01–s04, ADR-001/002/003. Drift Notes: none recorded as `#### DRIFT`. Declared ASSUMPTIONs, routed Note and not re-raised: share success detected by `share-recipients` markup (S01); "Share not found" copy, shared `#share-result` slot, Leave icon (S03); `record_first_open(db, share)` naming (S04). The ADR-003 "known bias" that a deleted list cascades away its shares was dismissed as a finding (declared in ADR-003 § Consequences).

Guardrails Coverage: 9 checked, 0 findings
Filter summary: 23 validated, 1 downgraded, 0 withdrawn

Partition strategy: vertical-slice
Partition map: S01-share-and-view(14 files), S02-recipient-lockout(4 files), S03-revoke-and-leave(9 files), S04-record-first-open(5 files)

## Coverage Matrix

| Surface | Evidence read | Positive proof | Falsifier attempted | Result |
|---|---|---|---|---|
| ADR-003 `get_list_access` contract (S01 SC01) | src/app/core/access.py:17-36, TestListAccess | owner/recipient/None per contract | mutant drops `recipient_id` filter; drops `ended_at` filter | covered (both killed) |
| Read routes use helper, pass `role` (page, fragment, todo, search) | pages.py, todo_lists.py:121-138, todos.py | recipient reads, stranger gets today's response | grep for role-less renders; ended share; unknown id | covered |
| FR1 trimmed, case-insensitive match, tie-break, refusals | todo_lists.py:141-205 | six refusal cases, live walk | strip removed (killed); tab, name-addr, case duplicates | covered |
| Shared-with-me sidebar: one query, count, order, ended excluded | access.py:50-72, shared_lists.html | statement-count test | `count()` mutant; `order_by` removed | finding (5, 8) |
| Recipient read-only rendering | todo_item.html, todo_list_content.html | controls absent in page/fragment/todo/search | checkbox `checked` removed; keyboard reach | finding (4, 6) |
| Every changing route refuses recipient (FR3, NFR-Security) | all `@router.post/put/patch/delete` | 403 and DB unchanged, per route | 7 mutants removing role checks/filters | finding (3: reorder_lists mutant survives) |
| Revoke (FR2) | revoke_share | ends only target, keeps row, list-scoped | 9 mutants | covered |
| Leave (FR4) | leave_list | ends own share, HX-Redirect /app | "end all list shares" mutant | finding (1) |
| Re-share creates new row | share_list, TestReshare | new row, old ended | – | covered |
| FR5 first open recorded once, right share | access.py:39-47, two call sites | TestFirstOpen | guard removed (killed); list+recipient filter mutant | finding (2) |
| Read routes now write | access.py:43-47 | – | SQLite lock repro on repeat open | finding (9) |
| XSS owner data → recipient | all sharing templates | autoescape | live payloads in name/description/title/note/email | covered |
| CSS injection via `color` | todo_lists.py:54,86,289,317 | – | `red;background:url(...)` | finding (20) |
| CSRF, email oracle, IDOR | deps.py cookie, share_list | SameSite=lax | cross-site POST; registered-email probing | covered; finding (21) |
| Deletion completeness `_verify_list_access` | git grep | removed from src | docs grep | finding (19) |
| Outcome: personas, stories, non-goals, metric | PRD, live HTTP walk on scratch copy | every US01–US05 walked | stale page, typo share, metric period | finding (22-24) |

## Findings

### Code

#### Finding 1 - MEDIUM - Leave test does not detect a Leave that ends other recipients' shares

- **Reviewer**: S03 partition (code, gap, security)
- **Confidence**: 100
- **Location**: `tests/test_sharing.py:814` (`TestLeave.test_recipient_leaves`); guarded code `src/app/routes/todo_lists.py:274`
- **Scope relation**: primary
- **Finding**: Every leave test runs with the leaver holding the only active share, so ending every active share of the list on leave passes the suite.
- **Threatened assumption or invariant**: PRD NFR Security "a recipient never changes the share set except their own leave"; S03 FIS S04.
- **Evidence**: Mutant `for s in _active_shares(db, list_id): s.ended_at = utc_now()` -> 55 passed in tests/test_sharing.py. The equivalent revoke mutant is killed because the revoke test asserts Carol is untouched.
- **Impact**: A regression letting one recipient revoke everyone's access ships green.
- **Suggested fix**: In `test_recipient_leaves`, also share the list with `carol`; after Bob leaves assert Carol's share `ended_at is None` and she still appears in the owner's recipients response.
- **Verification needed**: Re-run the mutant; it must fail.
- `Class:` code-defect
- `Routing:` Fix - test-only, mechanical, uniquely determined.

#### Finding 2 - MEDIUM - First-open tests do not pin recording to this share only

- **Reviewer**: S04 partition (code, gap)
- **Confidence**: 100
- **Location**: `tests/test_sharing.py:1037-1066` (`test_reshare_records_on_new_share`); code `src/app/core/access.py:43-45`
- **Scope relation**: primary
- **Finding**: Changing the update filter from `ListShare.id == share.id` to `(list_id, recipient_id)` passes all sharing tests, because the re-share test opens the old share before revoking it.
- **Threatened assumption or invariant**: S04 OC01/S07 "the ended share keeps its own earlier first-opened time unchanged", including an empty one.
- **Evidence**: Mutant run in temp copy: 55 passed.
- **Impact**: A regression that stamps ended, never-opened shares as opened inflates the PRD success metric silently.
- **Suggested fix**: Add a test: share to Bob, revoke unopened, re-share, Bob opens via the fragment; assert new share has a time and the old one stays `None`.
- **Verification needed**: Re-run the mutant; the new test must fail.
- `Class:` code-defect
- `Routing:` Fix - one added test, no production change.

#### Finding 3 - MEDIUM - reorder_lists lockout test cannot detect the regression it guards

- **Reviewer**: S02 partition (gap, security)
- **Confidence**: 100
- **Location**: `tests/test_sharing.py:602-614` (`test_reorder_lists_skips_shared_list`); code `src/app/routes/todo_lists.py:359-365`
- **Scope relation**: primary
- **Finding**: The shared list sits at position 0 and is posted at index 0, so a write would store the same value; removing the owner filter from `reorder_lists` passes the whole suite.
- **Threatened assumption or invariant**: PRD NFR-Security "100% of mutating list and todo routes refuse a recipient, each covered by a test".
- **Evidence**: Mutant dropping `TodoList.user_id == user_id` -> 118 passed.
- **Impact**: A future cross-user write through reorder would ship green.
- **Suggested fix**: Give the shared list a non-zero stored position (or post it at a different index) and assert it is unchanged.
- **Verification needed**: Re-run the mutant; expect a failure.
- `Class:` code-defect
- `Routing:` Note - S02 FIS scenario S05 itself fixes "position 0" and the posted order, so the test follows its scenario (fis-mutability § Proof assertions); the scenario needs amending first.

#### Finding 4 - LOW - "Shared with me" entries are not keyboard reachable

- **Reviewer**: S01 partition (code, UI)
- **Confidence**: 75
- **Location**: `src/app/templates/partials/shared_lists.html:8-13`
- **Scope relation**: primary
- **Finding**: Each entry is a clickable `div` with no tabindex, role, or key trigger.
- **Threatened assumption or invariant**: FR3 "a recipient opens a shared list" for all users.
- **Evidence**: Same pattern as pre-existing `todo_list_item.html:1-10`.
- **Impact**: Keyboard-only recipients can reach a shared list only by URL.
- **Suggested fix**: `tabindex="0" role="link"` plus `hx-trigger="click, keyup[key=='Enter']"`, or an `<a href>`; ideally for own-list items too.
- **Verification needed**: Manual keyboard pass.
- `Class:` ambiguous-intent
- `Routing:` Note - parity with the existing sidebar; fix shape not unique (downgraded from MEDIUM: pattern inherited from own-list items).

#### Finding 5 - LOW - Zero incomplete count in "Shared with me" is never asserted

- **Reviewer**: S01 partition (gap)
- **Confidence**: 100
- **Location**: `tests/test_sharing.py:292-318`; code `src/app/core/access.py:62`
- **Scope relation**: primary
- **Finding**: `func.count(Todo.id)` -> `func.count()` shows 1 for an empty list and passes all tests.
- **Threatened assumption or invariant**: FR3 "the same count the owner's sidebar shows".
- **Evidence**: Mutant M1: 55 passed.
- **Impact**: Plausible refactor regression undetected.
- **Suggested fix**: Assert the empty "Trip" entry shows `<span class="list-count">0</span>`.
- **Verification needed**: Mutant fails.
- `Class:` code-defect
- `Routing:` Fix - one assertion.

#### Finding 6 - LOW - Recipient checkbox completion state is never asserted

- **Reviewer**: S01 partition (gap)
- **Confidence**: 100
- **Location**: `tests/test_sharing.py:398-408`; template `src/app/templates/partials/todo_item.html:20`
- **Scope relation**: primary
- **Finding**: Removing `checked` from the recipient's disabled checkbox passes all tests.
- **Threatened assumption or invariant**: S01 S07 / FR3 completion state shown.
- **Evidence**: Mutant M3: 55 passed.
- **Impact**: Completed todos could show unchecked to recipients.
- **Suggested fix**: Assert the completed item's checkbox carries `checked` and `disabled`, and the open item's does not carry `checked`.
- **Verification needed**: Mutant fails.
- `Class:` code-defect
- `Routing:` Fix - one assertion.

#### Finding 7 - LOW - No test guards `hx-params="none"` on Revoke

- **Reviewer**: S03 partition (code, gap)
- **Confidence**: 100
- **Location**: `src/app/templates/partials/share_recipients.html:11`; `tests/test_sharing.py` `TestRevokeLeaveControls`
- **Scope relation**: primary
- **Finding**: The earlier S03 review fixed Revoke leaking the typed email into the DELETE query string; removing the attribute passes all tests.
- **Threatened assumption or invariant**: A fixed review finding stays fixed.
- **Evidence**: Mutant: 55 passed.
- **Impact**: Silent regression leaks a half-typed email into URLs/logs.
- **Suggested fix**: Assert every `revoke-share-btn` carries `hx-params="none"`.
- **Verification needed**: Mutant fails.
- `Class:` code-defect
- `Routing:` Fix - one assertion.

#### Finding 8 - LOW - Sharing-order assertion catches a removed ORDER BY only by chance

- **Reviewer**: S01 partition (gap)
- **Confidence**: 100
- **Location**: `tests/test_sharing.py:310`; code `src/app/core/access.py:70`
- **Scope relation**: primary
- **Finding**: Without `order_by`, SQLite returns GROUP BY order over random UUIDs; the test failed 2 of 5 runs.
- **Threatened assumption or invariant**: S01 S06 "in the order they were shared".
- **Evidence**: Mutant M2, 5 runs: 2 failed, 3 passed.
- **Impact**: Flaky guard on an ordering requirement.
- **Suggested fix**: Set explicit `created_at` values against UUID order, or assert a 3+ share order.
- **Verification needed**: Mutant fails 5/5.
- `Class:` code-defect
- `Routing:` Note - several valid shapes.

#### Finding 9 - LOW - No-op first-open UPDATE takes the SQLite write lock on every repeat recipient open

- **Reviewer**: S04 partition (code)
- **Confidence**: 100
- **Location**: `src/app/core/access.py:43-47`; callers `src/app/routes/pages.py:139-140`, `src/app/routes/todo_lists.py:124-125`
- **Scope relation**: primary
- **Finding**: When nothing updates, the transaction is left open holding a RESERVED lock until the session closes.
- **Threatened assumption or invariant**: A read route's no-op path has no side effects.
- **Evidence**: Repro on temp file DB: concurrent INSERT -> `database is locked` (0.2s timeout).
- **Impact**: Millisecond contention at prototype scale; widens the recorded failed-commit-500 window.
- **Suggested fix**: Skip the UPDATE when `share.first_opened_at` is already set, or `db.rollback()` on a no-op.
- **Verification needed**: Lock repro passes; query count unchanged.
- `Class:` code-defect
- `Routing:` Note - two valid remedies; sub-threshold at this scale.

#### Finding 10 - LOW - Search does not escape LIKE wildcards

- **Reviewer**: S01 partition (code)
- **Confidence**: 100
- **Location**: `src/app/routes/todos.py:60`
- **Scope relation**: pre_existing
- **Finding**: `q="%"` or `"_"` matches every todo.
- **Threatened assumption or invariant**: FR3 substring search by title.
- **Evidence**: Probe on a shared list returned all items; still scoped to the authorized list.
- **Impact**: Wrong results only.
- **Suggested fix**: Escape `%`, `_`, `\` with `escape="\\"`.
- **Verification needed**: Test with a literal `%`.
- `Class:` code-defect
- `Routing:` Note - pre_existing.

#### Finding 11 - LOW - One active share per (list, recipient) is not enforced in the database

- **Reviewer**: Boundary Pass
- **Confidence**: 75
- **Location**: `src/app/database.py` `ListShare.__table_args__`; `src/app/routes/todo_lists.py` `share_list`, `leave_list`
- **Scope relation**: primary
- **Finding**: Only an app-level check-then-insert prevents duplicates; if two active rows ever exist, Leave ends only `.first()` and the recipient keeps access.
- **Threatened assumption or invariant**: ADR-003 "at most one active share per list and recipient".
- **Evidence**: No partial unique index; handlers have no `await` so the race is unreachable in one process today.
- **Impact**: None today; latent cross-story coupling between S01 and S03.
- **Suggested fix**: Partial unique index `(list_id, recipient_id) WHERE ended_at IS NULL`.
- **Verification needed**: Insert of a duplicate active share fails.
- `Class:` code-defect
- `Routing:` Note - ADR-003 left index vs app check to the story; the story chose the app check.

#### Finding 12 - LOW - "Share not found" error is never shown to the owner

- **Reviewer**: S03 partition (code)
- **Confidence**: 75
- **Location**: `src/app/routes/todo_lists.py` `revoke_share` 404 branch; htmx 2.0.4 in `base.html:22`
- **Scope relation**: primary
- **Finding**: htmx 2 does not swap 4xx; a double revoke shows the generic toast and leaves a stale Revoke row.
- **Threatened assumption or invariant**: S03 ASSUMPTION that the copy reaches the user.
- **Evidence**: htmx 2 default responseHandling; app.js:349 toast.
- **Impact**: Confusing UI; data correct.
- **Suggested fix**: Re-render recipients with 200 for an already-ended share, or accept.
- **Verification needed**: Manual double revoke.
- `Class:` ambiguous-intent
- `Routing:` Note - product choice.

#### Finding 13 - LOW - Collection query lives in the "single-list access" module

- **Reviewer**: S01 partition (code)
- **Confidence**: 75
- **Location**: `src/app/core/access.py:1, 50-72`
- **Scope relation**: primary
- **Finding**: `get_shared_with_me` contradicts the module docstring and ADR-003's single-list scope.
- **Threatened assumption or invariant**: ADR-003 Decision split.
- **Evidence**: Docstring line 1.
- **Impact**: Discoverability only.
- **Suggested fix**: Update the docstring or move the function.
- **Verification needed**: None.
- `Class:` ambiguous-intent
- `Routing:` Note - placement unspecified.

#### Finding 14 - LOW - Empty shared list tells a recipient "Add your first task above!"

- **Reviewer**: S01 partition / Outcome (carried from S01 FIS observation F3)
- **Confidence**: 100
- **Location**: `src/app/templates/partials/todos_list.html:11`
- **Scope relation**: primary
- **Finding**: Empty-state copy is not role-gated; the recipient has no add input.
- **Threatened assumption or invariant**: FR3 read-only view is coherent.
- **Evidence**: Confirmed live as recipient on an empty list.
- **Impact**: Confusing copy.
- **Suggested fix**: Role-gate the second sentence.
- **Verification needed**: Recipient fragment of empty list lacks the text.
- `Class:` code-defect
- `Routing:` Note - copy for the recipient is not specified.

#### Finding 15 - LOW - Recipient emails lazy-load one query per share

- **Reviewer**: S01 partition (carried from S01 FIS observation F4)
- **Confidence**: 100
- **Location**: `src/app/templates/partials/share_recipients.html:6`
- **Scope relation**: primary
- **Finding**: N+1 over active shares in share, GET shares and revoke responses.
- **Threatened assumption or invariant**: Query cost proportional to need.
- **Evidence**: `share.recipient.email` lazy relationship.
- **Impact**: Negligible at a handful of users.
- **Suggested fix**: `joinedload(ListShare.recipient)` in `_active_shares`.
- **Verification needed**: Statement count constant in recipients count.
- `Class:` code-defect
- `Routing:` Note - sub-threshold at prototype scale.

#### Finding 16 - LOW - "Shared with me" is unreachable on a phone

- **Reviewer**: Outcome (carried from S01 FIS observation)
- **Confidence**: 100
- **Location**: `src/app/static/css/styles.css:647`
- **Scope relation**: pre_existing
- **Finding**: Sidebar is `display:none` below 768px with no toggle.
- **Threatened assumption or invariant**: docs/PRODUCT.md "the responsive web UI is the mobile experience".
- **Evidence**: CSS rule.
- **Impact**: Phone recipients reach shared lists only by link.
- **Suggested fix**: Sidebar toggle (separate work).
- **Verification needed**: Visual check at 375px.
- `Class:` code-defect
- `Routing:` Note - pre_existing.

#### Finding 17 - LOW - A failed first-open commit turns a recipient's read into a 500

- **Reviewer**: S04 partition (carried from S04 FIS review Note)
- **Confidence**: 100
- **Location**: `src/app/core/access.py:46-47`
- **Scope relation**: primary
- **Finding**: No handling around the metric write.
- **Threatened assumption or invariant**: Reads are not blocked by metric writes.
- **Evidence**: FIS records the choice "the function commits itself".
- **Impact**: Rare 500 on a locked DB.
- **Suggested fix**: Product decision whether to swallow a lost metric write.
- **Verification needed**: n/a.
- `Class:` ambiguous-intent
- `Routing:` Note - product call.

#### Finding 18 - LOW - Header buttons accumulate duplicate click listeners

- **Reviewer**: S01/S03 partitions (carried from S03 FIS observation)
- **Confidence**: 100
- **Location**: `src/app/static/js/app.js` `initButtonHandlers`
- **Scope relation**: pre_existing
- **Finding**: Re-run on every `htmx:afterSwap`; Share and Leave follow the pattern, so one click can fire several `GET /shares`.
- **Threatened assumption or invariant**: One click, one request.
- **Evidence**: Listener bound per swap.
- **Impact**: Redundant requests; harmless today.
- **Suggested fix**: Delegated listener on `document`.
- **Verification needed**: One request per click after several swaps.
- `Class:` code-defect
- `Routing:` Note - pre_existing pattern.

### Gap

#### Finding 19 - LOW - Project docs still describe the deleted `_verify_list_access` and owner-only authorization

- **Reviewer**: S02 partition; Boundary Pass (deletion completeness)
- **Confidence**: 100
- **Location**: `CLAUDE.md:33`, `CLAUDE.md:42`, `docs/ARCHITECTURE.md:23`, `docs/ARCHITECTURE.md:63`, `docs/requirements-discovered.md:59`, `docs/decisions-discovered.md:42`
- **Scope relation**: secondary
- **Finding**: Failure mode: stale rules. These still name `_verify_list_access` and say another user's list is always a 404; DECISIONS.md was updated, these were not.
- **Threatened assumption or invariant**: Project Rules Context matches the code in force.
- **Evidence**: `git grep _verify_list_access` outside specs/ADRs.
- **Impact**: A future agent writes an inline owner filter (recipient gets 404 not 403).
- **Suggested fix**: Name `get_list_access` and the owner/recipient/none contract in CLAUDE.md Routes and ARCHITECTURE.md; annotate the discovered docs.
- **Verification needed**: grep returns nothing in those files.
- `Class:` spec-stale
- `Routing:` Note - `andthen:ship` lands learnings into project docs.

### Security

#### Finding 20 - MEDIUM - Owner-controlled list color injects CSS into recipients' views

- **Reviewer**: S01 partition (security); Outcome (confirmed live)
- **Confidence**: 100
- **Location**: `src/app/routes/todo_lists.py:54`, `src/app/routes/todo_lists.py:86`, `src/app/routes/todo_lists.py:289`, `src/app/routes/todo_lists.py:317`; sinks `src/app/templates/partials/shared_lists.html:14`, `src/app/templates/partials/todo_list_content.html:9`
- **Scope relation**: primary
- **Finding**: A05 Injection (CSS). Source: `color` form field on create/update, stored unvalidated. Sink: `style="background-color: {{ color }}"` now rendered in another user's sidebar and list view.
- **Threatened assumption or invariant**: PRD NFR-Security (recipients cannot be affected beyond reading); the project's own schema rule `^#[0-9a-fA-F]{6}$` (`src/app/models/todo_list.py:11,24`), which routes never apply.
- **Evidence**: Probe `red;background:url(https://evil/x)` reaches recipient `/app`, page and fragment. Autoescape blocks attribute breakout, not declarations inside `style`.
- **Impact**: An owner can track when and from where a recipient opens a list, or overlay the recipient's page. No script runs.
- **Suggested fix**: Validate `color` inline against `^#[0-9a-fA-F]{6}$` in `create_list` and `update_list` (ADR-001), returning the error partial "Invalid color" with 200 like the other validation failures; add tests.
- **Verification needed**: Posting `red;background:url(x)` to create and update leaves nothing stored and returns the error; existing hex tests still pass.
- `Class:` code-defect
- `Routing:` Fix - rule already declared in the project's schema, inline-validation convention fixed by ADR-001; mechanically secure.

#### Finding 21 - LOW - Share route confirms whether an email is registered

- **Reviewer**: S01 partition (security)
- **Confidence**: 75
- **Location**: `src/app/routes/todo_lists.py:194-200`
- **Scope relation**: primary
- **Finding**: A07 enumeration. "No user with that email" vs success distinguishes accounts, no rate limit.
- **Threatened assumption or invariant**: Account existence not disclosed.
- **Evidence**: Copy mandated by PRD FR1; `auth.py:112` already discloses it to unauthenticated users.
- **Impact**: No new exposure.
- **Suggested fix**: None; accepted risk.
- **Verification needed**: None.
- `Class:` ambiguous-intent
- `Routing:` Note - PRD-mandated behaviour.

### Outcome

#### Finding 22 - LOW - Stale-page errors tell the recipient to "try again"

- **Reviewer**: Outcome
- **Confidence**: 75
- **Location**: `src/app/static/js/app.js:349-364`
- **Scope relation**: secondary
- **Finding**: Surprise. After a revoke or delete, search, sidebar click and Leave return 404 and the toast says "Please try again", which can never succeed.
- **Threatened assumption or invariant**: PRD edge case "recovery: reloads".
- **Evidence**: Walked: fragment, search and leave all 404 after revoke.
- **Impact**: Cosmetic; reload fixes it.
- **Suggested fix**: 404/403 copy "This list is no longer available – reload the page", or `HX-Redirect: /app`.
- **Verification needed**: Revoke with recipient page open, then search.
- `Class:` code-defect
- `Routing:` Note - copy and mechanism not uniquely determined.

#### Finding 23 - LOW - The success metric has no documented query, and its period is ambiguous

- **Reviewer**: Outcome
- **Confidence**: 75
- **Location**: `docs/specs/let-people-share-their-lists/prd.md` § Success Metrics; `src/app/database.py` `ListShare`
- **Scope relation**: primary
- **Finding**: Unmeasurable metric (partly). Data supports it; nothing defines whether the open must fall inside the period.
- **Threatened assumption or invariant**: US05 product team can produce the number.
- **Evidence**: Scratch DB query gave 3 shares, 2 opened, 66.7%.
- **Impact**: Different people compute different numbers.
- **Suggested fix**: Clarify period semantics in the PRD; document the canonical SQL.
- **Verification needed**: PRD decision.
- `Class:` ambiguous-intent
- `Routing:` Note - PRD-side, `andthen:clarify`.

#### Finding 24 - LOW - Mistaken, immediately revoked shares count against the metric

- **Reviewer**: Outcome (Critic)
- **Confidence**: 50
- **Location**: `docs/specs/let-people-share-their-lists/prd.md` § Success Metrics
- **Scope relation**: primary
- **Finding**: Unmeasurable-metric distortion: a typo share revoked at once stays in the denominator.
- **Threatened assumption or invariant**: Every denominator share was meant for its recipient.
- **Evidence**: Walked share -> revoke; row counted.
- **Impact**: At a handful of users, a few corrections move the metric by points.
- **Suggested fix**: PRD decides whether to exclude shares ended unopened within N minutes.
- **Verification needed**: PRD decision.
- `Class:` ambiguous-intent
- `Routing:` Note - PRD-side.

## Compliance

- Guidelines: new code follows todo-app/CLAUDE.md conventions (ORM model in database.py, router per resource, keyword-only TemplateResponse, error partial at 200 for validation, docstrings, file-consistent `Optional`/`| None`).
- Architecture: ADR-003 followed: one helper, collection queries filter on `user_id`, shares ended not deleted. Finding 13 notes the module scope.
- Security awareness: autoescape everywhere; owner `onclick` JS-string contexts render only for the owner (pre-existing self-XSS, not widened).
- UI/UX: read-only rendering consistent; Findings 4, 14, 16 noted.

## Trust-Boundary Map

- Share email form -> strip + `EmailStr._validate` + case-insensitive lookup -> `list_shares` insert (owner-only via `get_list_access`).
- Path `list_id`/`share_id` -> `get_list_access` role gate + list-scoped share filter -> update `ended_at`.
- Owner list name/description/todo fields -> Jinja autoescape -> recipient HTML.
- Owner list `color` -> no validation -> `style=` in recipient HTML (Finding 20).
- Recipient GET page/fragment -> `get_list_access` -> conditional UPDATE `first_opened_at` (Findings 9, 17).
- Session cookie (SameSite=lax, httponly) -> all POST/DELETE; no CSRF token (pre-existing, not widened).

## Critic Coverage

- Code: assumptions on fail-safe role gating, no-op side effects, single active share; about 30 mutations across partitions (8 survived or were flaky, all listed); hidden coupling via htmx triggers, `hx-push-url`, OOB ids, Sortable handles, expiry after commit.
- Gap: every FIS Acceptance Scenario and Structural Criterion of S01–S04 mapped to code and test; test-contract falsification per important assertion.
- Security: IDOR on all single-list routes, stranger vs nonexistent responses, stored XSS live probes, CSS injection, CSRF, enumeration, LIKE wildcards.
- Outcome: personas Owner, Recipient (with and without own lists), Product team; narrowings hunted across FR1–FR5 (none found); unhappy paths include ghost email, case duplicates, forged mutations, stale pages, list deletion, re-share, empty list.

## Verification Evidence

- `uv run pytest -q` (fast = full tier, docs/KEY_DEVELOPMENT_COMMANDS.md) – 118 passed in 4.76s at ee4116a.
- Mutation runs in temporary copies – see Findings 1-3, 5-8; working tree untouched.
- Runtime – app run from a scratch copy on its own DB, journeys walked over HTTP with curl.
- Lint/types – none configured (KEY_DEVELOPMENT_COMMANDS.md).
- Visual validation – not run in this review; S01/S03 recorded passes.

## Verdict

**Overall readiness: PASS** - code PASS, gap PASS, security PASS, outcome PASS

### Gap

| Dimension     | Score | Threshold | Status |
|---------------|-------|-----------|--------|
| Functionality | 9/10  | >= 7      | PASS |
| Completeness  | 9/10  | >= 9      | PASS |
| Wiring        | 10/10 | >= 8      | PASS |

**Overall: PASS**

## Next Steps

1. `--fix` round: Findings 20 (color validation + tests), 1, 2, 5, 6, 7 (test additions).
2. Amend S02 FIS scenario S05, then strengthen the reorder test (Finding 3).
3. At ship: update CLAUDE.md and ARCHITECTURE.md for `get_list_access` (Finding 19).
4. PRD: `andthen:clarify` on Success Metrics period and mistaken shares (Findings 23, 24).
5. Remaining Notes are optional polish.

## Remediation Status

- **Finding 1 - Leave test does not detect a Leave that ends other recipients' shares** - RESOLVED - test_recipient_leaves shares with Carol and asserts her share stays active; leave-ends-all mutant fails
- **Finding 2 - First-open tests do not pin recording to this share only** - RESOLVED - new TestFirstOpen::test_reshare_unopened_records_on_new_share_only; list+recipient filter mutant fails
- **Finding 3 - reorder_lists lockout test cannot detect the regression it guards** - RESOLVED - user-approved round: S02 FIS S05 amended (scenario-only) to position 3; test sets it and asserts it stays 3; owner-filter mutant now fails (old test passes on it)
- **Finding 4 - "Shared with me" entries are not keyboard reachable** - SURFACED - routed Note; parity with own-list sidebar items, fix shape not unique
- **Finding 5 - Zero incomplete count in "Shared with me" is never asserted** - RESOLVED - S06 test asserts list-count 0 inside the Trip entry; count() mutant fails
- **Finding 6 - Recipient checkbox completion state is never asserted** - RESOLVED - test_page_and_fragment asserts checked+disabled on the completed todo only; mutant fails
- **Finding 7 - No test guards `hx-params="none"` on Revoke** - RESOLVED - TestRevokeLeaveControls asserts hx-params="none" on every revoke button; mutant fails
- **Finding 8 - Sharing-order assertion catches a removed ORDER BY only by chance** - SURFACED - routed Note; several valid test shapes
- **Finding 9 - No-op first-open UPDATE takes the SQLite write lock on every repeat recipient open** - SURFACED - routed Note; two valid remedies, sub-threshold at prototype scale
- **Finding 10 - Search does not escape LIKE wildcards** - SURFACED - routed Note; pre_existing
- **Finding 11 - One active share per (list, recipient) is not enforced in the database** - SURFACED - routed Note; ADR-003 left index vs app check to the story
- **Finding 12 - "Share not found" error is never shown to the owner** - SURFACED - routed Note; product choice on revoke idempotency
- **Finding 13 - Collection query lives in the "single-list access" module** - SURFACED - routed Note; placement unspecified
- **Finding 14 - Empty shared list tells a recipient "Add your first task above!"** - SURFACED - routed Note; recipient copy not specified
- **Finding 15 - Recipient emails lazy-load one query per share** - SURFACED - routed Note; sub-threshold at prototype scale
- **Finding 16 - "Shared with me" is unreachable on a phone** - SURFACED - routed Note; pre_existing
- **Finding 17 - A failed first-open commit turns a recipient's read into a 500** - SURFACED - routed Note; product call recorded in S04 FIS
- **Finding 18 - Header buttons accumulate duplicate click listeners** - SURFACED - routed Note; pre_existing pattern
- **Finding 19 - Project docs still describe the deleted `_verify_list_access` and owner-only authorization** - SURFACED - routed Note; spec-stale docs for andthen:ship
- **Finding 20 - Owner-controlled list color injects CSS into recipients' views** - RESOLVED - create_list/update_list reject colors not matching ^#[0-9a-fA-F]{6}$ with "Invalid color"; TestListColorValidation red first (6 failed), now green
- **Finding 21 - Share route confirms whether an email is registered** - SURFACED - routed Note; PRD-mandated FR1 copy
- **Finding 22 - Stale-page errors tell the recipient to "try again"** - SURFACED - routed Note; copy and mechanism not uniquely determined
- **Finding 23 - The success metric has no documented query, and its period is ambiguous** - SURFACED - routed Note; PRD-side, andthen:clarify
- **Finding 24 - Mistaken, immediately revoked shares count against the metric** - SURFACED - routed Note; PRD-side, andthen:clarify
