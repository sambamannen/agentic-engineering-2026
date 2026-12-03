# Record first open

**Plan**: docs/specs/let-people-share-their-lists/plan.json
**Story-ID**: S04

## Feature Overview and Goal

**Intent**: The product team can only tell whether sharing solves the "others can't see my list" problem if each share shows whether its recipient ever actually looked at the list; this story makes the PRD's success metric (≥ 70% of shares opened at least once) countable.

**Expected Outcomes**:

- [OC01] Each share carries the time its recipient first looked at the list, by its page or its "Shared with me" entry, and that time never moves afterwards.
- [OC02] Nothing else – search, other fragments, the owner's own use, a stranger's or an ended share's request – records an open, so the count reflects recipients really looking.


## Required Context

- `docs/specs/let-people-share-their-lists/prd.md#fr5-record-first-open` – every acceptance criterion is this story's, including which requests count as an open.
- `docs/specs/let-people-share-their-lists/prd.md#success-metrics` – the metric the recorded time feeds: all shares of lists that still exist, ended ones included.
- `docs/adrs/ADR-003-list-share-access-model.md#decision` – `ListShare.first_opened_at` and `get_list_access`, whose returned active share is the one an open is recorded on.


## Acceptance Scenarios

- **S01 [OC01] [runtime] A recipient's first open by page records the time**
  - **Given** the owner's list "Groceries" is shared with Bob and Bob has never opened it
  - **When** Bob loads `/app/lists/{id}` for "Groceries"
  - **Then** the page renders read-only as before, and Bob's share now carries a first-opened time between the request's start and end

- **S02 [OC01] [runtime] A recipient's first open by "Shared with me" click records the time**
  - **Given** the owner's list is shared with Bob and Bob has never opened it
  - **When** Bob clicks its "Shared with me" entry (the list content fragment `GET /api/lists/{id}`)
  - **Then** the fragment renders as before, and Bob's share carries a first-opened time

- **S03 [OC01] Later opens keep the first time**
  - **Given** Bob's share on the owner's list already carries a first-opened time of 2026-01-01 09:00
  - **When** Bob loads the list page, and then clicks its "Shared with me" entry
  - **Then** both respond as usual and the share's first-opened time is still 2026-01-01 09:00

- **S04 [OC02] Search, todo requests and the app page record nothing**
  - **Given** the owner's list holding "Buy milk" is shared with Bob and Bob has never opened it
  - **When** Bob loads `/app` (seeing the list under "Shared with me"), searches the list for "milk", and requests the "Buy milk" todo
  - **Then** each responds as usual and Bob's share still has no first-opened time

- **S05 [OC02] The owner's opens record nothing**
  - **Given** the owner's list is shared with Bob and Bob has never opened it
  - **When** the owner loads the list page and clicks the list in "My Lists"
  - **Then** Bob's share still has no first-opened time

- **S06 [OC01,OC02] Only the active share records, and only for its own recipient**
  - **Given** the owner's list is shared with Bob and with Carol, neither has opened it, and Dave's earlier share on it has ended without being opened
  - **When** Bob opens the list page, and Dave requests the list page and the list fragment
  - **Then** Bob's share carries a first-opened time, Carol's share and Dave's ended share still have none, and Dave gets today's no-access responses (redirect to `/app`, 404 "List not found")

- **S07 [OC01] Sharing again starts a new, unopened share**
  - **Given** Bob opened the owner's list on an earlier share, which the owner then revoked, and the owner has shared the list with Bob again
  - **When** Bob opens the list by its "Shared with me" entry
  - **Then** the new share carries a first-opened time from this open, and the ended share keeps its own earlier first-opened time unchanged


## Structural Criteria

- **SC01** `get_list_access` keeps the plan's "Single-list access contract" shared decision unchanged: it reads and never writes, so the four read routes that use it only record an open where the page and fragment routes ask for it.
- **SC02** Recording is a conditional write that sets `first_opened_at` only where it is still empty, so no code path – a repeated or concurrent open included – can overwrite a recorded time.


## Scope & Boundaries

### Work Areas
- `src/app/core/access.py` – a first-open recording function beside `get_list_access`
- `src/app/routes/pages.py` – `app_list_page` records an open for a recipient
- `src/app/routes/todo_lists.py` – `get_list` records an open for a recipient
- `tests/test_sharing.py` – `TestFirstOpen`

### What We're NOT Doing
- A report, route or admin view computing the success metric – the PRD only asks that it be countable from the stored times; counting is a query over `list_shares`.
- Recording later opens, an open count or a last-opened time – FR5 records the first open only.
- Counting `/app` as an open, even if it renders a shared list's entry, or making `/app` auto-select a shared list – story S01 keeps `/app` on own lists.
- Changing how revoke and leave end shares, or re-sharing – story S03; this story only relies on a re-share being a new row with an empty first-opened time.
- Any change to the visible page or fragment – recording is invisible to both users.


## Architecture Decision

**Approach**: a small function in `src/app/core/access.py` that marks a share's first open with a conditional update (`first_opened_at IS NULL`) and commits, called only by `app_list_page` and `get_list` after `get_list_access` returns role `"recipient"` with its active share.
**Why this over the floor**: the floor – setting the time inside `get_list_access` – is ruled out by FR5's "Search and other fragment requests do not count": the helper also serves `get_todo` and `search_todos`, and the plan's shared decision fixes its contract.


## Constraints & Gotchas

- **Constraint**: the read routes never committed before; the recording function's write is lost unless it commits on the request's session – Workaround: the function commits itself, and tests assert on a fresh read of the share (`db_session.refresh`), not on the object the route touched.
- **Constraint**: SQLite returns `DateTime` columns naive although `utc_now` is timezone-aware – Workaround: tests compare a recorded time with a window built from naive UTC values, or compare stored values with stored values (S03, S07), never an aware value with a stored one.


## Implementation Plan

### Implementation Tasks

- **TI01** `src/app/core/access.py` has a function that records a share's first open as now (`src/app/database.py#utc_now`) only when its `first_opened_at` is empty, by one conditional update, and commits
  - `get_list_access` itself is not changed.
  - ASSUMPTION: the conditional update is the guard against overwriting (SC02), rather than a read-then-write check – a team preferring ORM attribute writes would accept the lost-update window at a handful of users.
  - **Verify**: `tests/test_sharing.py#TestFirstOpen::test_record_first_open_sets_once` – calling it on a fresh share sets a time; calling it again on a share already holding a time leaves that time unchanged; `get_list_access` called for a recipient leaves `first_opened_at` empty
  - **SATISFIES**: SC01, SC02, S03

- **TI02** `app_list_page` and `get_list` call TI01's function with the active share when `get_list_access` returns role `"recipient"`, after access is confirmed, and their responses are otherwise unchanged
  - Depends on TI01. No other route calls it.
  - **Verify**: `tests/test_sharing.py#TestFirstOpen` – S01 (time within the request window) and S02 through the real routes; S03's pre-set time unchanged after page and fragment; S04's `/app`, search and `GET /api/todos/{id}` leave the share empty; S05's owner page and fragment leave it empty; S06's Carol and ended-share Dave stay empty and Dave gets redirect/404; S07's re-share records on the new share only, the ended share's time unchanged
  - **SATISFIES**: S01, S02, S03, S04, S05, S06, S07

- **TI03** The whole suite still passes with recording in place
  - Depends on TI02.
  - **Verify**: `cmd: uv run pytest -q` – all tests pass, story S01's `TestRecipientReadOnly` and `TestSharedWithMe::test_section_costs_one_query` included
  - **SATISFIES**: SC01


## Implementation Observations

- ASSUMPTION: the recording function is named `record_first_open(db, share)` and takes the active share `get_list_access` returned – a different name changes only the call sites.
- Test harness: `conftest.py`'s `client` shares the test's `db_session`, so an uncommitted write stayed visible and a mutation dropping `record_first_open`'s `db.commit()` passed every test. The `first_opened` test helper now rolls the session back before reading, so the tests see only what the request committed (the Constraints & Gotchas trap); with it, the no-commit mutation fails 5 tests.
- Mutation checks (each reverted): dropping the `first_opened_at IS NULL` guard, the commit, the page call, or the fragment call, or recording inside `get_list_access`, each turns `TestFirstOpen` red.
- No visible change (FIS: "Any change to the visible page or fragment" is out of scope), so no visual-validation pass ran.
- Tests were written directly in `tests/test_sharing.py` with the file's existing helpers, before the code: 5 recording tests red, the 3 "records nothing" guards green as expected before the change.

#### Chain Attestation

- [OC01] A share carries its recipient's first open, which never moves: S01, S02, S03 and S07 are carried by TI01 (`record_first_open`, one conditional `UPDATE ... WHERE first_opened_at IS NULL` plus commit, SC02) and TI02 (called by `app_list_page` and `get_list` for role `"recipient"` only), proved by `TestFirstOpen` (`test_first_open_by_page`, `test_first_open_by_shared_with_me_click`, `test_later_opens_keep_first_time`, `test_reshare_records_on_new_share`, `test_record_first_open_sets_once`).
- [OC02] Nothing else records: S04–S06 are carried by TI02 limiting the call to those two routes and by TI01 leaving `get_list_access` read-only (SC01), proved by `test_app_search_and_todo_record_nothing`, `test_owner_opens_record_nothing`, `test_only_active_share_of_its_recipient_records` and the access-helper assertion in `test_record_first_open_sets_once`; TI03's full suite (118 passed) keeps S01's read-only and one-query tests green.
- Reviewed: fresh reviewer, `andthen:review --quick --fix` (code and gap lenses) against this FIS – 2 findings, OC01/OC02 claims held, no gap across S01–S07, SC01, SC02. Fixed: `record_first_open` committed on every recipient open, expiring everything the route had loaded (a repeat page open went from 11 to 19 queries for a recipient with 5 lists); it now commits only when the update set a time (repeat page open: 12). Open (Note, Routing: Note): a failed commit of the first-open write (for example a locked SQLite file) turns the recipient's read into the global 500 – the FIS chose "the function commits itself", and whether to swallow a lost metric write is a product call. Suite after the fix: 118 passed; the no-commit mutation still fails 5 tests.
