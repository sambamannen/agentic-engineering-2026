# Revoke and leave

**Plan**: docs/specs/let-people-share-their-lists/plan.json
**Story-ID**: S03

## Feature Overview and Goal

**Intent**: Sharing stays under control on both sides: an owner can see who can read a list and take access back, and a recipient can drop a list they no longer need, without losing the record the success metric counts.

**Expected Outcomes**:

- [OC01] An owner opening Share on a list sees everyone who currently has access and can revoke any one of them.
- [OC02] A recipient can leave a list shared with them and lands back on their own lists, with the list gone from "Shared with me".
- [OC03] An ended share (revoked or left) removes access at once but stays recorded, so it still counts for the success metric, and sharing again starts a fresh share.


## Required Context

- `docs/specs/let-people-share-their-lists/prd.md#fr2-manage-recipients` – every acceptance criterion is this story's.
- `docs/specs/let-people-share-their-lists/prd.md#fr4-leave-a-shared-list` – every acceptance criterion is this story's.
- `docs/specs/let-people-share-their-lists/prd.md#edge-cases` – the "revoke, then share again" and "list open when revoked" rows are this story's.
- `docs/specs/let-people-share-their-lists/prd.md#non-functional-requirements` – Security binds the three new routes: a recipient never changes the share set except their own leave, and a stranger gets the not-found response.
- `docs/adrs/ADR-003-list-share-access-model.md#consequences` – revoke and leave set `ended_at` and never delete (the `delete-orphan` trap).


## Acceptance Scenarios

- **S01 [OC01] Opening Share lists the current recipients**
  - **Given** the owner's list "Groceries" has active shares with `bob@example.com` and `carol@example.com`, and an ended share with `dave@example.com`; the owner's list "Trip" has no shares
  - **When** the owner opens Share on "Groceries", and then on "Trip"
  - **Then** "Groceries" lists `bob@example.com` and `carol@example.com`, each with a Revoke action, and not `dave@example.com`; "Trip" says it is not shared with anyone

- **S02 [OC01,OC03] Owner revokes a recipient**
  - **Given** "Groceries" is shared with Bob and Carol, and Bob has its page open
  - **When** the owner revokes Bob in the Share dialog
  - **Then** the dialog lists only `carol@example.com`; Bob's share still exists with an end time set and Carol's is untouched; Bob's next `/app` load shows no "Groceries" under "Shared with me", and his further requests from the open page answer as for a list that does not exist (the list page redirects to `/app`, the list fragment returns 404 "List not found")

- **S03 [OC01,OC03] Only the owner sees recipients or revokes**
  - **Given** "Groceries" is shared with Bob and Carol, and Eve has no access to it
  - **When** Bob asks for its recipients and asks to revoke Carol; Eve does the same; and the owner revokes a share that is already ended or that belongs to another list
  - **Then** Bob gets 403, Eve gets the 404 "List not found" a nonexistent list id gets, the owner's mismatched revoke gets 404, and no share's end time changes

- **S04 [OC02,OC03] Recipient leaves a shared list**
  - **Given** Bob is a recipient of "Groceries"
  - **When** Bob opens it, chooses Leave and confirms
  - **Then** he is taken to `/app`, his sidebar shows no "Groceries" under "Shared with me", his share still exists with an end time set, and the owner's Share dialog no longer lists `bob@example.com`; the owner's own view of "Groceries" offers no Leave action

- **S05 [OC02] Leave is refused when there is nothing to leave**
  - **Given** "Groceries" is owned by the owner, Eve has never had access, and Dave's share on it has ended
  - **When** the owner, Eve and Dave each request Leave on "Groceries"
  - **Then** the owner is refused with 403 and Eve and Dave get 404 "List not found", and no share changes

- **S06 [OC03] Sharing again after an end creates a new share**
  - **Given** the owner revoked Bob's share on "Groceries", and Carol left hers
  - **When** the owner shares "Groceries" again with `bob@example.com` and `carol@example.com`
  - **Then** both succeed; each now has one ended share and one new active share with no first-open time, the dialog lists each email once, and both see "Groceries" under "Shared with me" again


## Structural Criteria

- **SC01** The revoke and leave routes resolve access through story S01's `get_list_access` (plan shared decision "Single-list access contract") and end a share only by setting `ended_at`; neither removes the row from `TodoList.shares` or deletes it.


## Scope & Boundaries

### Work Areas
- `src/app/routes/todo_lists.py` – recipients, revoke and leave routes
- story S01's Share-recipients partial – the not-shared-yet message and a Revoke action per recipient
- `src/app/templates/partials/todo_list_content.html` – Leave action in the recipient's list header
- `src/app/templates/app.html`, `src/app/static/js/app.js` – opening Share loads the recipients; Leave confirmation
- `tests/test_sharing.py` – new test classes

### What We're NOT Doing
- Recording or changing `first_opened_at` – story S04 (FR5); this story only asserts that a new share starts with it empty.
- A confirmation step before revoke – the PRD asks one only for Leave; revoke is one click in the dialog and is undone by sharing again.
- Notifying a recipient of a revoke, or live removal from a page they have open – out of scope per the PRD (no notifications, no live updates); they see it on their next request.
- Changing story S01's share route or story S02's changing-route checks – this story relies on them as they are.
- Hard-deleting ended shares, or any cleanup of them – they are the metric's record.


## Architecture Decision

**Approach**: three routes beside story S01's share route in `todo_lists.py` – list recipients, revoke one share, leave – each authorizing through `get_list_access` and ending a share by setting `ended_at`, per ADR-003. See ADR: `docs/adrs/ADR-003-list-share-access-model.md`
**Flow**: Share opens → `GET` recipients into the dialog → Revoke → `DELETE` returns the refreshed recipients partial into the dialog. Leave → confirm → `POST` leave → `HX-Redirect: /app`.


## Constraints & Gotchas

- **Constraint**: `TodoList.shares` and `User.received_shares` carry `cascade="all, delete-orphan"`, so removing a share from either collection hard-deletes it – Workaround: set `ended_at` on the share object and commit; never `remove()` it (SC01).
- **Constraint**: `app.html`'s `htmx:afterRequest` handler closes its listed dialogs on any 2xx, and story S01 keeps the Share dialog out of that list – Workaround: keep it out, so a revoke's refreshed list stays visible; the Leave confirmation closes itself as `confirmDeleteList`'s dialog does.


## Implementation Plan

### Implementation Tasks

- **TI01** `GET /api/lists/{list_id}/shares` returns story S01's recipients partial with the list's active recipients by email in share order, or a not-shared-with-anyone message; a recipient gets the 403 error partial, a stranger the 404 "List not found" partial
  - ASSUMPTION: routes are `GET /api/lists/{list_id}/shares`, `DELETE /api/lists/{list_id}/shares/{share_id}` and `POST /api/lists/{list_id}/leave`, beside story S01's `POST /api/lists/{list_id}/shares` – a different S01 route shape moves them with it.
  - **Verify**: `tests/test_sharing.py#TestRecipientList` – S01's two dialogs (active only, ended excluded, empty message) and S03's recipient 403 and stranger 404 on this route
  - **SATISFIES**: S01, S03

- **TI02** `DELETE /api/lists/{list_id}/shares/{share_id}` ends that active share of the owner's list and returns the refreshed recipients partial; a recipient gets 403, a stranger 404 "List not found", and a share id that is not an active share of that list 404 – each changing nothing
  - Depends on TI01.
  - ASSUMPTION: an ended or foreign share id answers 404 with the error partial – a requirement that revoke is idempotent would make it return the list instead.
  - **Verify**: `tests/test_sharing.py#TestRevoke` – S02's dialog, row with `ended_at` set, Carol untouched, and Bob's following `/app`, list page and list fragment responses; S03's revoke clauses with every share's `ended_at` re-queried unchanged
  - **SATISFIES**: S02, S03, SC01

- **TI03** `POST /api/lists/{list_id}/leave` ends the caller's active share and responds with `HX-Redirect: /app`; the owner gets the 403 error partial, anyone without access the 404 "List not found" response, each changing nothing
  - ASSUMPTION: the owner's Leave is refused with 403 "Not authorized", as FR3 refuses other changes – a copy or status decision would change only that response.
  - **Verify**: `tests/test_sharing.py#TestLeave` – S04's redirect, ended row, Bob's `/app` without the entry and the owner's recipients response without `bob@example.com`; S05's three refusals with no `ended_at` changed
  - **SATISFIES**: S04, S05, SC01

- **TI04** Opening Share loads the TI01 response into the dialog, each recipient carries a Revoke action sending `DELETE` to the TI02 route that swaps the dialog's list, and the recipient's list header shows a Leave action (owner's does not) that confirms, then posts to the TI03 route
  - Follow `src/app/static/js/app.js#confirmDeleteList` and the `delete-confirm-btn` handler for the confirmation.
  - ASSUMPTION: Leave reuses the existing `delete-confirm-dialog` through a new `leave` type in `pendingDelete`: the dialog's title reads "Leave list", its confirm button "Leave", and confirming sends `htmx.ajax('POST', '/api/lists/{id}/leave')`, whose `HX-Redirect` takes the recipient to `/app`; the delete types keep their labels and `DELETE` verb – a design pass would give Leave its own dialog.
  - Depends on TI01–TI03.
  - **Verify**: `tests/test_sharing.py#TestRevokeLeaveControls` – the owner's list page holds the Share button and no Leave action, and `app.js` loads `/api/lists/{id}/shares` into the dialog when Share opens (asserted on the static script); the recipients response holds one revoke control per recipient targeting `/api/lists/{id}/shares/{share_id}`; the recipient's list page and list fragment hold the Leave action and no revoke control
  - **SATISFIES**: S01, S04

- **TI05** Sharing again after a revoke or a leave creates a new active share alongside the ended one
  - Story S01's already-shared check counts active shares only, and S01 proves it; this test confirms re-sharing after a revoke.
  - **Verify**: `tests/test_sharing.py#TestReshare` – S06 through the real routes: revoke Bob, Carol leaves, owner re-shares both; two rows per recipient, one ended, one active with `first_opened_at` empty; the recipients response lists each email once; both recipients' `/app` shows "Groceries" under "Shared with me"
  - **SATISFIES**: S06
