# Recipient lockout

**Plan**: docs/specs/let-people-share-their-lists/plan.json
**Story-ID**: S02

## Feature Overview and Goal

**Intent**: Sharing is only safe for the owner if "view-only" holds on every route, not just in the UI; this story makes the server refuse a recipient's every change and keeps strangers seeing exactly what they see today.

**Expected Outcomes**:

- [OC01] A recipient cannot change a shared list or any of its todos through any route: each attempt is refused and the data stays as it was.
- [OC02] Anyone without an active share on a list – never shared, ended share – gets the same response from each changing route as for a list that does not exist today.
- [OC03] The owner can still change their list and its todos exactly as before.


## Required Context

- `docs/specs/let-people-share-their-lists/prd.md#fr3-shared-with-me` – the 403-on-change and no-access criteria are this story's; the read side is story S01's.
- `docs/specs/let-people-share-their-lists/prd.md#non-functional-requirements` – both Security rows: one recipient test per changing route, one no-access test per route addressed by list id.
- `docs/adrs/ADR-003-list-share-access-model.md#decision` – the changing-route list, the single-list vs collection split, and retiring `_verify_list_access`.


## Acceptance Scenarios

- **S01 [OC01] A recipient cannot edit or delete a shared list**
  - **Given** owner `owner@example.com` has the list "Groceries" (description "Weekly", color `#3b82f6`) actively shared with `bob@example.com`
  - **When** Bob sends a list update renaming it to "Mine", and then a list delete
  - **Then** both requests are answered 403, and "Groceries" still exists with its name, description and color unchanged

- **S02 [OC01] A recipient cannot add a todo to a shared list**
  - **Given** Bob is an active recipient of "Groceries", which has 2 todos
  - **When** Bob creates a todo "Eggs" in it, and then a todo with an empty title
  - **Then** both are answered 403 with "Not authorized" (not "Title is required"), and "Groceries" still has exactly its 2 todos

- **S03 [OC01] A recipient cannot edit, complete, delete or reorder a shared todo**
  - **Given** Bob is an active recipient of "Groceries" holding "Milk" (open, position 0) and "Bread" (open, position 1)
  - **When** Bob updates "Milk"'s title to "Oat milk", toggles "Milk", deletes "Bread", and moves "Bread" to position 0
  - **Then** each is answered 403, and both todos still exist with their titles, completion state and positions unchanged

- **S04 [OC02] No active share gets today's response on every changing route**
  - **Given** Carol has never had access to the owner's list, and Dave had a share on it whose `ended_at` is set
  - **When** each of them sends a list update, a list delete, a todo create on that list, and an update, toggle, delete and reorder of one of its todos
  - **Then** each gets exactly what a nonexistent list gives today – list update and todo create 404 "List not found", list delete a bare 404, todo update and toggle 403 "Not authorized", todo delete and reorder a bare 403 – and nothing changes; a list update, delete and todo create on a list id that does not exist give the same responses

- **S05 [OC01] A recipient's sidebar reorder cannot move a shared list**
  - **Given** Bob owns lists "A" (position 0) and "B" (position 1), and is a recipient of the owner's "Groceries" at position 3 in the owner's order, so no index Bob posts can leave its position unchanged by accident
  - **When** Bob posts a list reorder naming "Groceries", "B", "A" in that order
  - **Then** "Groceries" keeps its position in the owner's order, and Bob's own lists take the order "B", "A"


## Structural Criteria

- **SC01** `_verify_list_access` no longer exists, and every changing single-list route (list update and delete, todo create, update, toggle, delete and reorder) authorizes through `get_list_access` per the plan's "Single-list access contract" shared decision.
- **SC02** The owner's change paths behave as before: the existing list and todo tests, owner-side and cross-user, pass unchanged.


## Scope & Boundaries

### Work Areas
- `src/app/routes/todo_lists.py` – `update_list`, `delete_list` on the helper
- `src/app/routes/todos.py` – `create_todo`, `update_todo`, `toggle_todo`, `delete_todo`, `reorder_todo` on the helper; `_verify_list_access` removed
- `tests/test_sharing.py` – recipient and no-access tests per changing route

### What We're NOT Doing
- Read routes and the share route – story S01 already moved them onto the helper; touching them again here is out of scope.
- Revoke and leave routes – story S03 (FR2, FR4); this story's tests end a share by setting `ended_at` in setup.
- Turning `reorder_lists` into a 403 – it stays a collection route filtered on `TodoList.user_id` (ADR-003), so a recipient's shared ids are skipped, as any unowned id is today (scenario S05).
- Unifying the 403/404 bodies across routes (bare `Response` vs error partial) – the PRD Decisions Log keeps each route's existing convention.
- Client-side handling of a recipient's 403 – the read-only views from story S01 offer no change control, and `app.js`'s generic error toast covers a forged request.


## Architecture Decision

**Approach**: Extend story S01's `get_list_access` to the seven changing routes as ADR-003 decides: owner proceeds, recipient gets 403, no access keeps the route's current response. See ADR: `docs/adrs/ADR-003-list-share-access-model.md`
**Why this over the floor**: the floor – leave `_verify_list_access` and the inline owner filters, which already refuse recipients – answers 404 on list update, list delete and todo create, against FR3's "respond 403" for a recipient's change; ADR-003 rejects adding share checks beside them (Alternative 6).


## Constraints & Gotchas

- **Constraint**: the access check must run before any input validation, or a recipient's invalid input gets a 200 validation message instead of 403 (scenario S02) – applies to `update_list`, `create_todo` and `update_todo`.
- **Constraint**: todo-level routes give a stranger 403 today because the todo exists, and must keep doing so (scenario S04) – the helper's "no access" maps to each route's current 403 there, not to 404; only a missing todo stays 404.
- **Constraint**: the recipient's 403 body follows the route's existing forbidden form: error partial "Not authorized" where the route renders partials (`update_list`, `create_todo`, `update_todo`, `toggle_todo`), bare `Response(status_code=403)` where it already returns bare responses (`delete_list`, `delete_todo`, `reorder_todo`).
  - ASSUMPTION: recipient 403 bodies follow each route's existing convention as above – a decision to unify error bodies would change only the response bodies, not the status codes.


## Implementation Plan

### Implementation Tasks

- **TI01** `update_list` and `delete_list` authorize through `get_list_access`: owner proceeds, recipient gets 403 with nothing changed, no access keeps today's 404
  - Follow the call pattern story S01's `get_list` uses.
  - **Verify**: `tests/test_sharing.py#TestRecipientLockout` – recipient update and delete each 403, list row's name, description and color unchanged and the list still present; `tests/test_sharing.py#TestNoAccessResponses` – Carol, Dave (ended share) and an unknown id get 404 "List not found" on update and a bare 404 on delete, with the list unchanged
  - **SATISFIES**: S01, S04

- **TI02** `create_todo` authorizes through `get_list_access` before validating the title: recipient gets 403 "Not authorized", no access keeps 404 "List not found"
  - **Verify**: `tests/test_sharing.py#TestRecipientLockout` – recipient create with "Eggs" and with an empty title each 403 with "Not authorized" in the body, todo count unchanged; `tests/test_sharing.py#TestNoAccessResponses` – Carol, Dave and an unknown list id get 404 "List not found", no todo created
  - **SATISFIES**: S02, S04

- **TI03** `update_todo`, `toggle_todo`, `delete_todo` and `reorder_todo` authorize through `get_list_access` on the todo's list, and `_verify_list_access` is gone
  - Recipient and no access both get each route's current 403 form; a missing todo stays 404.
  - **Verify**: `tests/test_sharing.py#TestRecipientLockout` – recipient update, toggle, delete and reorder each 403, both todos' titles, completion and positions unchanged; `tests/test_sharing.py#TestNoAccessResponses` – Carol and Dave get 403 "Not authorized" on update and toggle and a bare 403 on delete and reorder, nothing changed; then `cmd: test -z "$(git grep -n _verify_list_access -- src)"` – no reference remains
  - **SATISFIES**: S03, S04, SC01

- **TI04** A recipient's list reorder leaves the shared list's position untouched and reorders only their own lists
  - Expected to need no route change (`src/app/routes/todo_lists.py#reorder_lists` filters on owner); the test pins it.
  - **Verify**: `tests/test_sharing.py#TestRecipientLockout::test_reorder_lists_skips_shared_list` – after Bob's reorder, the shared list's `position` is unchanged and Bob's "B", "A" are at positions 1 and 2 in the posted order
  - ASSUMPTION: a shared id in a recipient's list reorder is skipped with 200, not answered 403, because ADR-003 keeps `reorder_lists` a collection route – a requirement that any mention of a shared id be refused would move this to 403.
  - **SATISFIES**: S05

- **TI05** The owner's change paths are unchanged
  - Depends on TI01–TI03.
  - **Verify**: `cmd: uv run pytest -q` – the whole suite passes, including `tests/test_todos.py`, `tests/test_todo_lists.py` and `tests/test_todos.py#TestTodoAccess` unchanged
  - **SATISFIES**: SC02


## Implementation Observations

- Todo-level routes (`update_todo`, `toggle_todo`, `delete_todo`, `reorder_todo`) authorize through `_owned_list` in `src/app/routes/todos.py`, a three-line wrapper over `get_list_access` that returns the list only for the owner, because recipient and no access share each route's existing 403 there. `create_todo`, `update_list` and `delete_list` call `get_list_access` directly, since recipient (403) and no access (404) differ.
- Tidy: `update_list` in `src/app/routes/todo_lists.py` dropped an unused sidebar `lists` query that was never passed to its template, and now renders errors through the module's existing `_error` helper.
- Verified: `uv run pytest -q tests/test_sharing.py::TestRecipientLockout` -> exit=0, 5 passed; `uv run pytest -q tests/test_sharing.py::TestNoAccessResponses` -> exit=0, 3 passed; `test -z "$(git grep -n _verify_list_access -- src)"` -> exit=0; `uv run pytest -q` (fast = full tier) -> exit=0, 100 passed; `tests/test_todos.py` and `tests/test_todo_lists.py` have no diff.
- Note (review, Routing: Note) – `src/app/routes/todos.py` `create_todo`: the recipient branch is tested before the no-access branch, the reverse of `update_list`/`delete_list`; behaves correctly.
- Note (review, Routing: Note) – `tests/test_sharing.py`: `todos_state` and the `TestRecipientLockout.shared` fixture's `TodoList(...)` call run past ~100 columns.
- Reviewed: a fresh reviewer subagent (`andthen:review --quick --fix`, code lens, against this FIS) found no defect in the route changes and confirmed all four attested claims; it raised 3 LOW findings, fixed 1 (added a recipient blank-name list update to `test_list_update_and_delete`, so `update_list`'s access-before-validation ordering is pinned), and 2 stay open as Notes above.
- Amendment (scenario-only, after mixed review 2026-12-03 Finding 3): S05's Given moved "Groceries" from position 0 to position 3. At 0 it was posted first, at index 0, so a reorder that wrongly wrote it stored the same value and the test could not fail; dropping the owner filter from `reorder_lists` passed the whole suite. Tags, Proof path and assertions are unchanged; the test sets position 3 in its setup.
