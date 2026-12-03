# ADR-003: List shares in their own table, checked by one access helper

## Status
Accepted

## Context
The PRD [Share a list (view-only)](../specs/let-people-share-their-lists/prd.md) reverses the private-lists Non-Goal for view-only sharing. A share links one list to one recipient. It records when it was created, when the recipient first opened it (FR5), and when it ended. Revoke (FR2) and leave (FR4) end a share; they don't delete it, so the success metric counts every share. There is at most one active share per list and recipient, and sharing again after an end creates a new share.

Today every route authorizes by ownership alone (the Still Current line "Authorization – per-user ownership checked in every route"). Lists are filtered on `TodoList.user_id`. Todos go through the private `_verify_list_access` in `src/app/routes/todos.py`. `src/app/routes/todo_lists.py` and `src/app/routes/pages.py` filter inline. Someone who doesn't own a list gets 404 at list level (`get_list`, `update_list`, `delete_list`, `create_todo`, the page route redirects to `/app`). At todo level they get 403 when the todo exists (`get_todo`, `update_todo`, `toggle_todo`, `delete_todo`, `reorder_todo`). PRD FR3 requires three things:
- A recipient may read a shared list: the page, the list fragment, todos, and search.
- A recipient gets 403 on every change.
- Anyone else gets each route's current not-found response.

Proportionality (`docs/PRODUCT.md`): prototype stage, a handful of users, one local process, no new services, no external infrastructure, no config surface. Schema changes recreate `todo.db` ([ADR-002](ADR-002-schema-evolution-create-all.md)).

## Decision
**Storage.** A new ORM model `ListShare` in `src/app/database.py`, table `list_shares`:
- `id`: UUID string, as for the other tables.
- `list_id`: foreign key to `todo_lists`.
- `recipient_id`: foreign key to `users`.
- `created_at`.
- `first_opened_at`: nullable.
- `ended_at`: nullable.

A share is *active* while `ended_at IS NULL`. Ownership stays on `TodoList.user_id`, and the owner has no share row. There is no permission column: a share means view-only. `TodoList.shares` and `User.received_shares` relationships carry `cascade="all, delete-orphan"`, so a list or user deleted through the ORM takes its shares with it. That follows the Still Current line "Cascades in the ORM, not the database".

**Enforcement.** One helper in a new module, `src/app/core/access.py`: `get_list_access(db, list_id, user_id)`. It returns the list, the caller's role (`"owner"` or `"recipient"`) and the active share (`None` for the owner). For a caller with no access it returns nothing. It replaces `_verify_list_access` and the inline single-list owner filters. Each route then does the following:
- **Read routes** let in either role: the list page `/app/lists/{id}`, `GET /api/lists/{id}`, `GET /api/todos/{id}` and `GET /api/todos/search`. They pass the role to the templates, which then hide edit, toggle, delete, drag, quick-add and Share controls from a recipient.
- **Changing routes** answer a recipient with 403 and change nothing. These are list update and delete, and todo create, update, toggle, delete and reorder.
- **No access** gets the response the route gives today for a nonexistent list.

The helper guards **single-list access only**. Collection queries keep filtering on `TodoList.user_id == user_id`: `get_lists`, the `create_list` max position, the sidebar re-renders, `reorder_lists`, and the `app_page`/`app_list_page` sidebars. A recipient's lists never enter the owner's ordering.

## Consequences
- **Easier**: "Who may see or change this list" is defined in one place, including what makes a share active, and every route asks the same question. Owner queries, `position` handling and the `(user_id, position)` index don't change. Edit access later is a change to the helper and the changing routes, plus a column.
- **Harder**: every single-list route is touched once to switch to the helper, and each needs a recipient test (the PRD's Security NFR asks for one per changing route). Templates now depend on a role variable.
- **Revoke and leave set `ended_at`; they never delete.** With `delete-orphan`, removing a share from `list.shares` would hard-delete the row and break FR2/FR4. Code ends a share by setting the timestamp. Only a cascade from a deleted list or user removes rows.
- **"One active share per list and recipient"** needs either a partial unique index (`sqlite_where=ended_at IS NULL`) or an app check. A plain `UniqueConstraint(list_id, recipient_id)` would block the PRD's "revoke, then share again" edge case. Which of the two to use is left to the story.
- **Known bias, kept on purpose** (raised by the second-opinion review): deleting a list cascades to its shares. The opened-share metric then silently loses shares of deleted lists, which contradicts the PRD's "every share ever created". This is a PRD-level inconsistency. The storage shape isn't changed to fix it.
- **Kept over the review's concern about query cost**: the "Shared with me" sidebar must not reuse `partials/todo_list_item.html`. That partial counts todos with a lazy `list.todos` (one query per list) and carries owner controls. It also must not render inside `#sidebar-lists`, which `reorder_lists` replaces. A separate partial fed by one joined query (share, list, owner email, and each list's incomplete-todo count through an outer join on `todos`) keeps the PRD's "≤ 1 extra query" NFR. `tests/test_sharing.py::TestSharedWithMe::test_section_costs_one_query` proves it: the page issues the same number of statements for 1 and 3 shared lists, and only that one statement reads `list_shares` and `todos`. An index on `(recipient_id, ended_at)` supports that query. The partial itself is a story-level detail.

**Reversal**: one-way door in practice. The data is disposable (ADR-002), but changing to a membership table or another enforcement shape means rewriting every list and todo route and its tests.

## Alternatives Considered
1. **Membership table that includes the owner, with a role column** – rejected. Owner and recipient would be looked up the same way. But every owner query, `create_list`, the `position` ordering and the ownership index would change, and `first_opened_at`/`ended_at` mean nothing on owner rows.
2. **A `permission` column on the share (`view` now)** – rejected for now. The PRD defers edit access and roles. Under ADR-002 a later column costs a model edit and deleting `todo.db`, and a column nothing reads would be untested dead state.
3. **Two helpers, `get_owned_list` and `get_viewable_list`** – rejected. Changing routes that must tell a recipient (403) from a stranger (404) would call both, and the rule would be spread across call sites.
4. **FastAPI `Depends()` guards (`require_list_owner`/`require_list_viewer`)** – rejected. `list_id` arrives from the path, the form or a todo's parent, and the response for failure differs by route: error partial or bare `Response`, 404 or 403.
5. **Recipient columns on `TodoList`** – rejected. They cannot hold several recipients or ended shares.
6. **Floor option – keep owner-only checks and add share checks where needed** – rejected. It is the smallest diff: keep `_verify_list_access`, and add an active-share query to the read routes and to the three routes that must turn 404 into 403 (`create_todo`, `update_list`, `delete_list`). The Decision buys one definition of an active share instead of about six copies of it, and one place to change for edit access.

## Implementation Notes
- Add `ListShare` and its relationships to `src/app/database.py`. The FIS states "delete `todo.db` before running the app" (ADR-002).
- Add `src/app/core/access.py` with `get_list_access`. Switch every single-list route to it and remove `_verify_list_access`.
- Tests:
  - every changing route returns 403 to a recipient;
  - every route gives a non-recipient its current response;
  - revoked and left shares lose access;
  - deleting a list or user cascades to its shares.

## Project Compliance
Fits prototype stage and the no-new-infrastructure non-goals (`docs/PRODUCT.md` Proportionality): one table, one module, no new dependency. It keeps the following Still Current lines and ADRs:
- HTML-over-the-wire responses and the HTMX error convention;
- inline validation ([ADR-001](ADR-001-inline-route-validation.md));
- schema recreation ([ADR-002](ADR-002-schema-evolution-create-all.md));
- ORM cascades.

It supersedes the Still Current line "Authorization – per-user ownership checked in every route".

## References
- [PRD: Share a list (view-only)](../specs/let-people-share-their-lists/prd.md): FR1–FR5, Data Requirements, Non-Functional Requirements, Edge Cases
- `docs/DECISIONS.md`: Still Current "Authorization", "Cascades in the ORM, not the database"
- [ADR-002](ADR-002-schema-evolution-create-all.md)
- `src/app/routes/todos.py` (`_verify_list_access`), `src/app/routes/todo_lists.py`, `src/app/routes/pages.py`
