# Share and view a list

**Plan**: docs/specs/let-people-share-their-lists/plan.json
**Story-ID**: S01

## Feature Overview and Goal

**Intent**: An owner who wants someone else to see a list today has to retype it or send screenshots that go stale; this story lets the owner give an existing user live, read-only access to it instead.

**Expected Outcomes**:

- [OC01] An owner shares one of their lists with another registered user by email from the list itself, and gets a clear message whenever the share cannot be made.
- [OC02] A recipient finds the lists shared with them in their own "Shared with me" sidebar section and reads each one as it currently stands, with no way to change it.
- [OC03] Anyone without an active share still cannot see a list they do not own, and gets the same response as today.


## Required Context

- `docs/specs/let-people-share-their-lists/prd.md#fr1-share-a-list-by-email` – every acceptance criterion is this story's, including the email resolution rule.
- `docs/specs/let-people-share-their-lists/prd.md#fr3-shared-with-me` – the read side of FR3 is this story's; its 403-on-change criterion is story S02's.
- `docs/specs/let-people-share-their-lists/prd.md#non-functional-requirements` – Security (read routes and the new share route), Usability (≤ 3 interactions) and Performance (≤ 1 extra query) bind here.
- `docs/specs/let-people-share-their-lists/prd.md#edge-cases` – the deleted-list, same-name, email-spelling and search rows are this story's.
- `docs/adrs/ADR-003-list-share-access-model.md#decision` – the `ListShare` storage, `get_list_access` and the read/changing route split, followed exactly.


## Acceptance Scenarios

- **S01 [OC01,OC02] [runtime] Owner shares a list and the recipient reads it**
  - **Given** owner `owner@example.com` has the list "Groceries" with an open todo "Milk" and a completed todo "Bread", and `bob@example.com` is a registered user with no access to it
  - **When** the owner opens Share on "Groceries", enters `bob@example.com` and submits, and Bob then loads the app and opens "Groceries" from his "Shared with me" section
  - **Then** the owner's dialog lists `bob@example.com` as a recipient, Bob's sidebar shows "Groceries" under "Shared with me" with `owner@example.com` and a count of 1, and the opened list shows "Milk" and "Bread" with their completion state and no control that changes anything

- **S02 [OC01] Email is trimmed and matched without regard to case**
  - **Given** `bob@example.com` is registered and has no access to the owner's list
  - **When** the owner submits ` Bob@Example.com ` (surrounding spaces)
  - **Then** the share goes to `bob@example.com`, and the dialog's recipient list shows `bob@example.com`

- **S03 [OC01] Accounts differing only by case are never guessed between**
  - **Given** `Bob@x.com` and `bob@x.com` are both registered
  - **When** the owner submits `BOB@x.com`, and then submits `bob@x.com`
  - **Then** the first submission shows "No user with that email" and shares nothing, and the second shares with the `bob@x.com` account only

- **S04 [OC01] Unshareable emails get a message and change nothing**
  - **Given** the owner's list is already shared with `bob@example.com`
  - **When** the owner submits, one at a time, `nobody@example.com` (no account), their own email, `bob@example.com`, an empty value, and `not-an-email`
  - **Then** each gets a message swapped into the dialog – "No user with that email", that the list can't be shared with yourself, that it is already shared with that user, and a validation message for the last two – and the set of shares is unchanged

- **S05 [OC01,OC03] Only the owner can share**
  - **Given** Bob is a recipient of the owner's list and Carol has no access to it
  - **When** Bob, and then Carol, submit a share request for that list naming a third user
  - **Then** Bob is refused with 403, Carol gets the same 404 "List not found" response a nonexistent list id gets, and no share is created

- **S06 [OC02] "Shared with me" shows each shared list apart from the user's own**
  - **Given** Bob owns a list named "Groceries" and has two lists shared with him, one of them also named "Groceries" with 3 incomplete todos, plus a third list whose share to him has ended
  - **When** Bob loads the app
  - **Then** a "Shared with me" section, separate from "My Lists", lists both active shared lists (not the ended one) in the order they were shared, each with its name, its owner's email and its incomplete-todo count, and his own "Groceries" stays under "My Lists"; a user with no lists shared with them sees no "Shared with me" section

- **S07 [OC02] A shared list opens read-only by page and by sidebar click**
  - **Given** Bob is a recipient of a list whose todos have notes, due dates, priorities and mixed completion
  - **When** Bob loads its page `/app/lists/{id}`, clicks its "Shared with me" entry (which loads the list content as a fragment), or requests one of its todos
  - **Then** each response shows the todos' titles, notes, due dates, priorities and completion state, and offers no quick-add, todo edit, todo delete, completion toggle, drag handle, list edit, list delete or Share action

- **S08 [OC02] A recipient searches a shared list**
  - **Given** Bob is a recipient of a list holding "Buy milk" and "Call mum", and Bob owns a list holding "Buy milk too"
  - **When** Bob searches the shared list for "buy"
  - **Then** only "Buy milk" is returned, without any change control

- **S09 [OC03] No active share means today's not-found response**
  - **Given** Carol has never had access to the owner's list, and Dave had a share on it that has ended
  - **When** each of them requests the list page, the list fragment, one of its todos, or a search in it
  - **Then** each gets today's response for a list they do not own: the page redirects to `/app`, the fragment and the search return 404 "List not found", and the todo returns 403

- **S10 [OC02] Deleting a shared list removes it for its recipients**
  - **Given** the owner's list is shared with Bob
  - **When** the owner deletes the list
  - **Then** its shares are gone, and Bob's next page load shows no entry for it under "Shared with me"


## Structural Criteria

- **SC01** `get_list_access(db, list_id, user_id)` in `src/app/core/access.py` follows the plan's "Single-list access contract" shared decision; the four read routes (list page, `GET /api/lists/{id}`, `GET /api/todos/{id}`, `GET /api/todos/search`) authorize through it and pass `role` to their templates.
- **SC02** Deleting a user through the ORM removes the shares they received and the shares of the lists they own.
- **SC03 [runtime]** The "Shared with me" section, its owners' emails and incomplete-todo counts included, costs one SQL statement per page load however many lists are shared.
- **SC04** Every response that renders a list's content or a todo for its owner – including the create, update and toggle responses this story does not otherwise change – still carries the owner's controls.


## Scope & Boundaries

### Work Areas
- `src/app/database.py` – `ListShare` model and relationships
- `src/app/core/access.py` – new, `get_list_access`
- `src/app/routes/todo_lists.py` – share route; `get_list` on the helper
- `src/app/routes/pages.py` – list page on the helper; "Shared with me" data for both app pages
- `src/app/routes/todos.py` – `get_todo` and `search_todos` on the helper; `role` passed by the routes that render todos
- `src/app/templates/app.html`, `partials/todo_list_content.html`, `partials/todo_item.html`, a new Share-recipients partial (`partials/share_recipients.html`, per the plan's shared decision) and a new "Shared with me" partial
- `src/app/static/js/app.js` – opening the Share dialog
- `tests/test_sharing.py` – new
- `docs/adrs/ADR-003-list-share-access-model.md` – the "Shared with me" query note

### What We're NOT Doing
- Changing routes (list update and delete, todo create, update, toggle, delete, reorder) keep their owner-only check (`_verify_list_access`, inline filters), so a recipient still gets today's 404/403 there – story S02 turns that into 403 through the helper and retires `_verify_list_access`.
- Listing recipients when the dialog opens, and revoke – story S03 (FR2). This story's dialog shows the recipient list only as the response to a share submission.
- Leave – story S03 (FR4).
- Recording `first_opened_at` – story S04 (FR5); the column exists, nothing writes it.
- A `permission` column, or a membership row for the owner – rejected in ADR-003.
- Normalising emails at login or registration – out of scope per the PRD Decisions Log.
- Auto-selecting a shared list on `/app` for a user with no lists of their own – `/app` keeps redirecting to the first own list only.


## Architecture Decision

**Approach**: ADR-003 as decided: a `ListShare` table owned through ORM cascades, and one `get_list_access` helper that the read routes use and that tells owner, recipient and stranger apart. See ADR: `docs/adrs/ADR-003-list-share-access-model.md`
**Why this over the floor**: the floor – an active-share query added beside each existing owner filter – is rejected in ADR-003 (Alternative 6): it copies the definition of an active share into every route, against the plan's single-list access contract that stories S02–S04 consume.
**Flow**: share route → `ListShare` row → page routes run one joined query for "Shared with me" → the entry's click loads `GET /api/lists/{id}` → `get_list_access` returns role `recipient` → templates hide every change control.


## Constraints & Gotchas

- **Constraint**: adding `list_shares` needs `todo.db` deleted before the app is run (ADR-002); tests are unaffected (in-memory database per test).
- **Constraint**: `todo_item.html`, `todos_list.html` and `todo_list_content.html` are rendered by changing routes too (`create_todo` via `todo_item_with_oob.html`, `update_todo`, `toggle_todo`). Once those templates gate controls on `role == "owner"`, a route that omits `role` silently strips the owner's controls, and no existing test asserts controls – Workaround: every route rendering these templates passes `role`, owner-side routes `"owner"` (SC04).
- **Constraint**: validation errors return status 200, and `app.html`'s `htmx:afterRequest` handler closes its listed dialogs on any 2xx – Workaround: keep the Share dialog out of that auto-close list, so a message or the updated recipient list stays visible.


## Implementation Plan

### Implementation Tasks

- **TI01** `ListShare` (table `list_shares`) exists with ADR-003's columns, `TodoList.shares` and `User.received_shares` with `cascade="all, delete-orphan"`, and an index on `(recipient_id, ended_at)`
  - One active share per list and recipient is enforced by the share route's already-shared check, not a database constraint.
  - ASSUMPTION: an app-level check, not a partial unique index, keeps "one active share" (ADR-003 leaves the choice to the story) – a concurrent-write requirement would add `sqlite_where=ended_at IS NULL` unique index.
  - **Verify**: `tests/test_sharing.py#TestShareStorage` – deleting a shared list through the route removes its shares; deleting the owner and deleting the recipient through the ORM each remove the affected shares and leave unrelated ones
  - **SATISFIES**: S10, SC02

- **TI02** `src/app/core/access.py#get_list_access` returns the list, role and active share per SC01, and nothing for a stranger, an ended share or a nonexistent list
  - Depends on TI01.
  - **Verify**: `tests/test_sharing.py#TestListAccess` – owner gets (list, "owner", None); active recipient gets (list, "recipient", share); ended share, stranger and unknown id get nothing
  - **SATISFIES**: SC01, S09

- **TI03** `POST /api/lists/{list_id}/shares` (in `todo_lists.py`) creates a share per FR1 and responds with the list's active recipients by email, or with the error partial at status 200
  - Validation inline per ADR-001, following `src/app/routes/auth.py#register`: check the trimmed input for empty first ("Email is required"), then `EmailStr._validate` it for the error only ("Invalid email format"). Match on the trimmed input, never on `_validate`'s return value, which lowercases the domain and would skew the exact-match tie-break.
  - The already-shared check and the recipient list in the response count active shares only (`ended_at IS NULL`, the plan's access contract). Match with `func.lower` on both sides so SQL folds both identically (ASCII, the PRD's assumption); several matches → keep only an exact stored match, else "No user with that email".
  - Authorize through `get_list_access`: recipient → 403 error partial "Not authorized", no access → 404 error partial "List not found".
  - ASSUMPTION: the route is `POST /api/lists/{list_id}/shares` answering a recipient 403 and a stranger 404, matching FR3's change rule – a different route shape from story S03's revoke design would move it.
  - ASSUMPTION: the messages are "No user with that email" (fixed by the PRD), "You can't share a list with yourself", "This list is already shared with that user", "Email is required" and "Invalid email format" – a copy decision would change only the strings.
  - **Verify**: `tests/test_sharing.py#TestShareList` – one test per scenario S02–S05 clause: the resolved recipient in the response and in `list_shares`, the case-only duplicate pair, each refusal's message with share count unchanged, and 403/404 with no share created; and sharing again with a user whose earlier share has ended succeeds, creating a new share with an empty first-open time, while the response's recipient list leaves the ended share out
  - **SATISFIES**: S02, S03, S04, S05

- **TI04** The owner's list header shows a Share action that opens a Share dialog in `app.html` with an email field posting to the TI03 route, its response swapped into the dialog
  - Follow `src/app/templates/app.html` edit-list dialog and `src/app/static/js/app.js#openEditListDialog` / `initButtonHandlers` (header buttons are wired by class). Share, enter email, submit: three interactions.
  - Depends on TI03.
  - ASSUMPTION: like the edit-list dialog, the Share form's URL is set at runtime by `app.js` from the header's list id, so it never appears in a list fragment; the fragment carries only the Share button – rendering a literal form URL in `todo_list_content.html` would let the Verify assert it instead.
  - **Verify**: `tests/test_sharing.py#TestShareDialog` – the owner's list page and list fragment contain the Share button (its class, with the list's `data-list-id` on `#list-content`), and the owner's `/app/lists/{id}` page contains the Share dialog's email form; the recipient's page and fragment contain no Share button
  - **SATISFIES**: S01, S07

- **TI05** `/app` and `/app/lists/{id}` render a "Shared with me" sidebar section, outside `#sidebar-lists`, from one joined query (share, list, owner email, incomplete-todo count) ordered by share creation; each entry loads `GET /api/lists/{id}` into `#main-content` and pushes `/app/lists/{id}`
  - A new partial; never `partials/todo_list_item.html` (lazy per-list count, owner controls), per ADR-003 Consequences.
  - Depends on TI01.
  - **Verify**: `tests/test_sharing.py#TestSharedWithMe` – section content, order, counts and same-name separation as in S06 (the ended share not shown), absence for a user with no shares, and S10's missing entry after delete; and `tests/test_sharing.py#TestSharedWithMe::test_section_costs_one_query` – counting statements on the test engine (`sqlalchemy.event` `before_cursor_execute`) for `/app` of a recipient with no own lists: the totals for 1 and for 3 shared lists are equal, exactly one statement reads `list_shares`, and every statement reading `todos` is that one
  - **SATISFIES**: S06, S10, SC03

- **TI06** The list page, `get_list`, `get_todo` and `search_todos` authorize through `get_list_access` and pass `role`; the list-content and todo templates render a recipient's view without quick-add, edit, delete, toggle, drag handle, list edit/delete or Share, completion still shown
  - No access keeps each route's current response (S09). Depends on TI02.
  - **Verify**: `tests/test_sharing.py#TestRecipientReadOnly` – for the page, the sidebar-click fragment, a todo and a search, a recipient's response holds the todos' titles, notes, due dates, priorities and completed state and none of `hx-post="/api/todos"`, `hx-patch`, `edit-todo-btn`, `delete-todo-btn`, `todo-drag-handle`, `edit-list-header-btn`, `delete-list-header-btn` or the Share action; search returns only the shared list's matches; Carol and an ended-share Dave get a redirect to `/app` on the page, 404 "List not found" on the fragment and the search, and 403 on the todo
  - **SATISFIES**: S07, S08, S09, SC01

- **TI07** Every route rendering list content or todos for the owner passes `role="owner"`, and the owner's views and fragments keep all their controls
  - Depends on TI06.
  - **Verify**: `tests/test_sharing.py#TestOwnerControls` – the owner's list page, list fragment (`GET /api/lists/{id}`), and the todo create, update, toggle, get and search responses contain the edit, delete, toggle and drag controls
  - **SATISFIES**: SC04

- **TI08** The walking skeleton runs end to end through real routes with two signed-in users on one `TestClient`
  - Follow `tests/test_todos.py#TestTodoAccess` for the second user's session cookie. Depends on TI04–TI06.
  - **Verify**: `tests/test_sharing.py#TestShareJourney::test_owner_shares_recipient_reads_read_only` – S01's Given/When/Then through `POST /api/lists/{id}/shares`, `/app` and `GET /api/lists/{id}`, with no direct database writes after setup
  - **SATISFIES**: S01

- **TI09** ADR-003's Consequences note on the "Shared with me" query says the incomplete-todo counts load in the same joined query and that a test proves the statement count (the PRD's first Open Question)
  - **Verify**: `cmd: git grep -n "test_section_costs_one_query" -- docs/adrs/ADR-003-list-share-access-model.md` – the note names the proving test
  - **SATISFIES**: SC03


## Implementation Observations

- Chain Attestation:
  - OC01: owners share by trimmed, case-insensitive email with an exact-match tie-break and a message for every refusal (S02–S05 via TI03 `TestShareList`, TI04 `TestShareDialog`, end to end via TI08 `TestShareJourney`).
  - OC02: recipients see active shares in a separate "Shared with me" section loaded by one statement, and read the list read-only by page, fragment, todo and search (S06–S08, S10 via TI01, TI05–TI08).
  - OC03: strangers and ended shares get today's not-found responses (S05, S09 via TI02, TI06).
- Falsifiability: removing each of the following made its owning test fail, and the code was then restored:
  - the `ended_at IS NULL` filter in the sidebar query, in `get_list_access` and in the already-shared check;
  - the exact-match tie-break;
  - the `role == "owner"` gate in `todo_item.html`.
- Runtime: the app ran from a copy of `src` against a scratch database, and the share flow worked end to end over HTTP. The user's `./todo.db` was not touched.
- ASSUMPTION: the Share dialog's success response is recognised client-side by its `share-recipients` markup, which clears the email field. Errors also return 200 (ADR-001), so the status code cannot tell them apart – a dedicated `HX-Trigger` header would replace the text check.
- NOTICED BUT NOT TOUCHING: `create_list`/`update_list` store `color` unvalidated, and it renders inside `style="background-color: …"`. Before sharing this only reached the owner's own pages; now an owner can inject CSS (tracking URL, overlay) into a recipient's sidebar and list view. Fix: validate `^#[0-9a-fA-F]{6}$` on create/update. Routing: Note (review F2), `andthen:implement-fix`.
- NOTICED BUT NOT TOUCHING: an empty shared list shows the owner's empty-state text "Add your first task above!" to a recipient who has no quick-add (`partials/todos_list.html`). Routing: Note (review F3).
- NOTICED BUT NOT TOUCHING: the share response lazy-loads each recipient's email, one query per active share (`partials/share_recipients.html`); fine at a handful of users. Routing: Note (review F4).
- NOTICED BUT NOT TOUCHING: shared sidebar items have no drag-handle spacer, so their color bar and name sit 28px left of own-list items. Routing: Note (visual P3).
- NOTICED BUT NOT TOUCHING, pre-existing: the sidebar is hidden at narrow widths with no toggle, so neither "My Lists" nor "Shared with me" can be reached on a phone; and `.list-item.active` has no dark-mode style. Routing: Note.
- Reviewed: `andthen:review --quick --fix`, code lens only. It found 0 Fix and 4 Notes:
  - F1 HIGH: the security lens should run over the sharing paths;
  - F2 MEDIUM: CSS injection through the list colour;
  - F3, F4 LOW.
  No fixes were applied and none of the three claims was falsified. Visual validation first failed on P1 (with many shares, "Shared with me" squeezed "My Lists" out of view and overflowed). The repair round fixed that P1 plus P3-a (email not cleared) and P3-c (padding and border token); re-validation passed every view in light and dark. Still open: F1, F2, F3, F4 and the P3 alignment.
