# Product Requirements Document: Share a list (view-only)

> **Source**: inline:sha256:95083c2c0484
> **Context**: Foundation lab F2 – "Let people share their lists." Reverses the `docs/PRODUCT.md` Non-Goal "Multi-user sharing of lists" for view-only sharing.
> **Related Assets**: `docs/PRODUCT.md` (Proportionality, Non-Goals), `docs/DECISIONS.md` (Authorization – per-user ownership), [ADR-002](../../adrs/ADR-002-schema-evolution-create-all.md) (schema changes recreate the database)


## Executive Summary

- **Problem**: An owner who wants a partner or colleague to see one of their lists can only retype it or send screenshots. Every list today is visible to its owner alone, so 0% of lists can be seen by anyone else.
- **Vision**: An owner gives another existing user read-only access to a list in a few seconds, and that user finds it in their own sidebar, always showing the list as it currently stands.
- **Target Users**: List owners who want someone else to see a list, and the existing app users they share it with.
- **Success Metrics**: at least 70% of shares get opened by their recipient at least once.

### Capabilities at a Glance
- **FR1: Share a list by email** _(Must / P0)_ – the owner adds an existing user as a view-only recipient from a Share dialog.
- **FR2: Manage recipients** _(Must / P0)_ – the owner sees who has access in the Share dialog and revokes anyone.
- **FR3: Shared with me** _(Must / P0)_ – a recipient sees shared lists in a separate sidebar section and opens them read-only.
- **FR4: Leave a shared list** _(Should / P1)_ – a recipient removes a share from their side.
- **FR5: Record first open** _(Should / P1)_ – the app records when a recipient first opens a shared list, which feeds the success metric.

### Scope Highlights
- **In scope**: sharing by email with existing users, view-only access, the recipient list with revoke, a "Shared with me" sidebar section, leaving a share.
- **Out of scope**: recipients editing or ticking off todos, roles, invitations for emails without an account, notifications, live updates.
- **MVP boundary**: view-only sharing between registered users, with owner revoke and recipient leave.

### Key Constraints, Assumptions & Dependencies
- *Constraint:* the app is a prototype with one local process and no new services or external infrastructure (`docs/PRODUCT.md` Proportionality). No email delivery and no real-time push.
- *Constraint:* adding a table means deleting `todo.db` ([ADR-002](../../adrs/ADR-002-schema-evolution-create-all.md)).
- *Open:* how access is modelled in the data and the authorization checks is left to `andthen:decide`. It replaces the Still Current "Authorization – per-user ownership" line in `docs/DECISIONS.md`. Settled by [ADR-003](../../adrs/ADR-003-list-share-access-model.md).


## Problem Definition

### Problem Statement
Every list is private to its owner: routes filter on `TodoList.user_id`, and another user's list returns 404. An owner who wants someone else to see a list (a shopping list for a partner, a trip checklist, a work checklist) has to retype it elsewhere or send screenshots. Those copies go stale the moment the owner ticks something off, so the other person works from an out-of-date list.

### Target Users
- **Owner**: an individual planner (`docs/PRODUCT.md` persona) who keeps a list and wants one or more specific people to be able to see it.
- **Recipient**: another registered user of the same app who needs to see the owner's list as it currently stands, without changing it.

### Desired Outcome
The owner shares a list once, and the recipient sees the owner's live list whenever they open it, instead of a stale copy. Nothing changes about how an owner uses their own lists: sharing is opt-in, per list, and revocable. Recipients cannot change anything, so the owner's list stays under the owner's control.

### Evidence & Context
- Foundation lab F2 asks for this feature to practise the clarify step. The scope was cut deliberately to the smallest version that solves the "let others see my list" problem.
- `docs/PRODUCT.md` rejected sharing on 2026-11-09 ("Keeps the product personal and the data model simple"). This PRD reverses that for view-only sharing only.


## Success Metrics

| Metric | Baseline | Target | How observed |
|--------|----------|--------|--------------|
| Share of shares opened by their recipient at least once | 0% (no sharing exists) | ≥ 70% of shares created in a period, counted over that period | The first-open time each share records (FR5), counted with a query over all shares of lists that still exist, ended (revoked or left) ones included. Shares of deleted lists are removed with the list and drop out of the count |


## Scope

### In Scope
- An owner shares one of their lists with an existing user by email (FR1).
- An owner sees the current recipients of a list and revokes each one (FR2).
- A recipient sees shared lists in a "Shared with me" sidebar section and opens them read-only, search included (FR3).
- A recipient leaves a share (FR4).
- Recording each share's first open by its recipient (FR5).

### Out of Scope
- Recipients adding, editing, deleting, completing or reordering todos, or editing the list itself. Deferred to a possible later "edit access" release.
- Roles or permission levels beyond view-only. Deferred.
- Invitations for an email that has no account, including pending shares that activate on registration. Deferred.
- Notifications of any kind (email, in-app, push). Email would need an external mail service, which `docs/PRODUCT.md` Proportionality rules out.
- Live updates while a recipient has the list open. Deferred.
- Public or link-based sharing (no account needed). Not requested.
- Team or project management features (assignment, workflows, reporting). Still a Non-Goal in `docs/PRODUCT.md`.

### MVP Boundary
View-only sharing of a list between registered users: the owner shares by email and revokes, and the recipient sees the list under "Shared with me" and can leave it.


## Functional Requirements

### User Stories

| ID | Story | Acceptance Criteria | Priority |
|----|-------|---------------------|----------|
| US01 | As an owner, I want to share a list with another user by email, so that they can see it without me retyping it | FR1 | Must / P0 |
| US02 | As an owner, I want to see who a list is shared with and revoke access, so that I stay in control of who sees it | FR2 | Must / P0 |
| US03 | As a recipient, I want lists shared with me in my sidebar, read-only and showing their current state, so that I always work from the owner's live list | FR3 | Must / P0 |
| US04 | As a recipient, I want to leave a share, so that lists I no longer need don't clutter my sidebar | FR4 | Should / P1 |
| US05 | As the product team, we want to know whether shared lists get opened, so that we can tell whether sharing solves the problem | FR5 | Should / P1 |

### Feature Specifications

#### FR1: Share a list by email
**Description**: An owner opens a Share dialog from one of their own lists and adds a recipient by entering that user's email. The recipient gets view-only access.

**Acceptance Criteria**:
- [ ] While viewing a list they own, the app shall show a Share action that opens the Share dialog.
- [ ] When the owner submits an email, the app shall resolve it to a user by trimming surrounding whitespace and comparing case-insensitively with registered emails; if more than one user matches that way, the user whose stored email equals the trimmed input exactly is chosen, and otherwise no user is found. The own-email and already-shared checks below apply to the resolved user.
- [ ] When the owner submits an email that resolves to an existing user who has no access to the list, the app shall give that user view-only access and show them in the dialog's recipient list.
- [ ] If the submitted email resolves to no existing user, then the app shall show "No user with that email" and share nothing.
- [ ] If the submitted email resolves to the owner, then the app shall show a message that the list can't be shared with yourself and share nothing.
- [ ] If the submitted email resolves to a user who already has access, then the app shall show a message that the list is already shared with that user and change nothing.
- [ ] If the submitted email is empty or not a valid email format after trimming, then the app shall show a validation message and share nothing.
- [ ] If a user who is not the list's owner submits a share request for it, then the app shall refuse it and share nothing.

**Inputs / Outputs**:
- **Inputs**: list id, recipient email.
- **Outputs**: a share record giving the recipient view-only access, and the updated recipient list in the dialog, or an error message.

**Priority**: Must / P0

#### FR2: Manage recipients
**Description**: The Share dialog lists everyone the list is shared with, and the owner can revoke each one.

**Acceptance Criteria**:
- [ ] When the owner opens the Share dialog, the app shall list each current recipient by email, or say the list is not shared with anyone.
- [ ] When the owner revokes a recipient, the app shall end that recipient's share (keeping it, marked ended, for measurement), remove their access, and remove them from the dialog's list.
- [ ] If a user who is not the list's owner requests a revoke, then the app shall refuse it and change nothing.

**Inputs / Outputs**:
- **Inputs**: list id, the recipient to revoke.
- **Outputs**: the current recipient list; the share marked ended.

**Priority**: Must / P0

#### FR3: Shared with me
**Description**: A recipient finds lists shared with them in a separate sidebar section and opens them read-only.

**Acceptance Criteria**:
- [ ] While a user has at least one list shared with them, the app shall show a "Shared with me" sidebar section, separate from their own lists, listing each shared list's name, its owner's email, and its number of incomplete todos (the same count the owner's sidebar shows), as of the page load.
- [ ] While a user has no lists shared with them, the app shall not show the "Shared with me" section.
- [ ] When a recipient opens a shared list, the app shall show its todos as they currently stand when the page is loaded: titles, notes, due dates, priorities and completion state.
- [ ] While a recipient views a shared list, the app shall offer no quick-add, edit, delete, completion toggle, reordering, list edit, list delete or Share action.
- [ ] While a recipient views a shared list, the app shall let them search its todos by title, as for their own lists.
- [ ] If a recipient sends a request to change a shared list or its todos (create, edit, delete, toggle, reorder), then the app shall respond 403 and change nothing, following the existing forbidden convention in `src/app/routes/todos.py`.
- [ ] If a user opens a list that is neither theirs nor shared with them (never shared, revoked, left, or deleted), then each route shall give the response it gives today for a nonexistent list (the page route redirects to `/app`; `/api` list routes return 404; todo routes keep their current 404/403).

**Inputs / Outputs**:
- **Inputs**: the signed-in user; list id.
- **Outputs**: sidebar section; read-only list page.

**Priority**: Must / P0

#### FR4: Leave a shared list
**Description**: A recipient removes a share from their side.

**Acceptance Criteria**:
- [ ] While viewing a list shared with them, the app shall offer a Leave action.
- [ ] When the recipient confirms Leave, the app shall end their share (kept, marked ended, for measurement), remove their access, remove the list from their "Shared with me" section, and take them back to their own lists.
- [ ] When a recipient has left a list, the app shall no longer show them in the owner's Share dialog.
- [ ] If the user has no access to the list when Leave is requested, then the app shall respond as for a list that does not exist.
- [ ] If the list's owner requests Leave on their own list, then the app shall refuse it and change nothing.

**Inputs / Outputs**:
- **Inputs**: list id.
- **Outputs**: the share marked ended; navigation back to the recipient's own lists.

**Priority**: Should / P1

#### FR5: Record first open
**Description**: The app records when a recipient first opens each list shared with them, so the success metric can be computed.

**Acceptance Criteria**:
- [ ] When a recipient first opens a shared list, either by loading its full page (`/app/lists/{id}`) or by clicking its "Shared with me" sidebar entry (which loads the list's content as a fragment), the app shall record the time on that share. Search and other fragment requests do not count.
- [ ] When a recipient opens the same shared list again, the app shall keep the first recorded time unchanged.
- [ ] When the owner opens their own list, the app shall record nothing.

**Inputs / Outputs**:
- **Inputs**: the recipient opening a shared list.
- **Outputs**: a first-opened time on the share record.

**Priority**: Should / P1

### User Flows
1. **Share**: the owner opens their list → Share → enters a recipient's email → the recipient appears in the dialog. The recipient loads the app → sees the list under "Shared with me" → opens it read-only.
2. **Revoke**: the owner opens Share → revokes the recipient → on their next page load the recipient no longer sees the list, and opening an old link responds as for a list that does not exist.
3. **Leave**: the recipient opens a shared list → Leave → confirms → lands on their own lists. The owner's dialog no longer lists them.
4. **Failure**: the owner enters an email with no account, their own email, or a recipient who already has access → sees a message → nothing changes.

### UI Wireframes
- None. The Share dialog follows the existing Shoelace dialogs in `app.html`, and "Shared with me" follows the existing sidebar list section (Decisions Log).

### Data Requirements
- A share links one list to one recipient user, with view-only access, the time it was created, the time the recipient first opened it (empty until then), and the time it ended (empty while active). Revoke and leave set the ended time instead of deleting the share, so the success metric counts every share of a list that still exists. There is at most one active share per list and recipient; re-sharing after it ended creates a new share.
- Deleting a list, or deleting either user, removes its shares, through ORM cascades (SQLite foreign keys are not enforced, `docs/DECISIONS.md`), proven by a test. The app has no user-deletion route.
- How this is modelled is left to `andthen:decide` (Open Questions). Settled by [ADR-003](../../adrs/ADR-003-list-share-access-model.md).


## Non-Functional Requirements

| Category | Requirement | Threshold / Target |
|----------|-------------|--------------------|
| Security | A recipient can never change a shared list or its todos through any route | 100% of mutating list and todo routes refuse a recipient, each covered by a test |
| Security | A user without access gets the same response for another user's list as for a list that doesn't exist | On every route addressed by list id, the same response that route gives a nonexistent list id today, covered by a test |
| Usability | Sharing a list takes few steps from the list view | ≤ 3 interactions: Share, enter email, submit |
| Performance | The sidebar with shared lists loads as fast as today | No more than one extra query per page load for the "Shared with me" section, its todo counts included |


## Edge Cases

| Scenario | Expected Behavior | Recovery Path |
|----------|-------------------|---------------|
| The owner deletes a shared list | Its shares go with it, and the list disappears from every recipient's sidebar on their next page load | None needed |
| A recipient has a shared list open when it is revoked or deleted | The open page shows stale data until the next load. Any further request is answered as for a list that does not exist | The recipient reloads and lands on their own lists |
| A shared list has the same name as one of the recipient's own lists | Both appear, in their separate sidebar sections; the shared one shows the owner's email | None needed |
| The owner shares a list, revokes, then shares again with the same user | The old share stays ended; a new share is created with an empty first-open time | None needed |
| The owner types `Bob@Example.com` with a trailing space and the recipient registered as `bob@example.com` | The share goes to `bob@example.com` | None needed |
| Two accounts differ only by email case (`Bob@x.com`, `bob@x.com`) and the owner types `BOB@x.com` | "No user with that email"; nothing is shared. Typing either stored spelling exactly shares with that account | The owner types the exact address |
| The recipient types a search in a shared list | Results come only from that shared list, read-only | None needed |


## Constraints & Assumptions

### Constraints
- Prototype stage, one local process, a handful of users, and no new services, external infrastructure or config surface (`docs/PRODUCT.md` Proportionality). This rules out email notifications and real-time push.
- Schema changes recreate `todo.db`, and local data is lost ([ADR-002](../../adrs/ADR-002-schema-evolution-create-all.md)).
- Validation stays inline in route handlers, with errors returned as the error fragment with status 200 ([ADR-001](../../adrs/ADR-001-inline-route-validation.md)).
- HTML-over-the-wire with HTMX and Shoelace, and no JSON API (`docs/DECISIONS.md` Still Current).

### Assumptions
- Case-insensitive email matching folds ASCII letters (A–Z) only, which is enough for a handful of users.
- Recipients are users of the same app instance with their own accounts.
- Owners share lists with a handful of people at most. No limit on the number of recipients is needed at this scale.
- The recipient's "Shared with me" order is not user-controlled: it is a stable order such as share creation time.

### Dependencies

| Dependency | Why It Matters |
|------------|----------------|
| `andthen:decide` on the access model | Every list and todo route's ownership check has to account for recipients. How that is modelled binds every later story |
| `docs/PRODUCT.md` Non-Goals and Value Propositions | Must agree with this PRD, or `plan` and `decide` will flag the contradiction |


## Open Questions

- Can the "Shared with me" section load the shared lists, their owners' emails and their incomplete-todo counts in one query, as the Performance NFR requires? The owner's sidebar counts with one query per list, and ADR-003 describes the query without the count. → `andthen:plan`: prove the query count with a test, and update ADR-003's note on that query.
- How is shared access modelled in the data and enforced in the routes? A share table with a permission column, or a membership table that also covers the owner? Do routes get one shared access helper? This replaces the "Authorization – per-user ownership" Still Current line. → `andthen:decide` Settled by [ADR-003](../../adrs/ADR-003-list-share-access-model.md).


## Decisions Log

| Decision | Rationale | Alternatives Considered |
|----------|-----------|-------------------------|
| Reverse the "no sharing" Non-Goal for view-only sharing. Team and project management stay rejected | User decision in the clarify interview: the "let others see my list" need is real, and view-only keeps the owner in control | Keep lists private (no PRD) |
| The problem is letting others **see** a list | The confirmed need is visibility without retyping | Working on a list together; handing a list off |
| MVP: view-only, existing users, the owner revokes | Smallest version that solves the problem | The whole sharing direction in phases; view and edit in the first version |
| An email with no account gets "No user with that email" | A prototype with a handful of known users; showing a typo plainly is more useful than hiding which accounts exist | The same message either way; pending invites |
| Shared lists sit in a separate "Shared with me" sidebar section with the owner's email | Easy to tell apart from your own lists, and no question of where they sort | Mixed into your own lists with a badge |
| Recipients can leave a share | Otherwise a recipient is stuck with shares they never asked for | Only the owner revokes |
| The success metric counts shares of lists that still exist; deleting a list removes its shares from the count | Settled in planning: ADR-003 cascades a list's shares on delete, and at a handful of users the bias is small and visible. Keeping shares past their list would change ADR-003's storage | Keep shares after the list is deleted (nullable list link or soft-deleted lists) |
| A recipient's sidebar reorder that names a shared list is ignored (200, nothing changes) rather than answered 403 | Per ADR-003, `reorder_lists` is a collection route over the user's own lists; the Security requirement's "refuse" is met because nothing changes, and the UI never sends a shared id | Answer 403 when any shared id appears |
| Revoke and leave end a share instead of deleting it | Keeps the success metric honest: deleted shares would silently drop out of the count | Count active shares only; drop the metric |
| A user without access gets each route's existing not-found response; a recipient's change request gets 403 | No behaviour change beyond sharing; follows existing conventions | Unify every route to 404; return a 200 error fragment |
| A first open is the full list page load or the list content loaded by clicking a "Shared with me" entry | These are the moments the recipient actually looks at the list. Sidebar entries load the list as a fragment (`partials/todo_list_item.html`), so counting full page loads alone would undercount the success metric | Full page loads only, with shared entries forced to load the full page; counting search and other fragments too |
| The owner manages recipients in a Share dialog on the list | Adding, viewing and revoking all in one place | Add only, with revoking somewhere else |
| Recipients see changes on their next page load | No real-time infrastructure in a single-process prototype | Live updates by polling or server-sent events |
| The success metric is the share of shares opened by their recipient | Measures whether sharing solves the visibility problem, not just whether people share | Share of users who share; no metric |
| No design pass before planning: reuse the existing Shoelace dialog and sidebar patterns | Two small UI additions that fit existing patterns | Run ui-ux-design first |
| The share email is trimmed and matched case-insensitively; among case-only duplicates the exact match wins, else "No user with that email". Login and registration are unchanged | Sign-up stores emails as typed and login matches exactly (`src/app/routes/auth.py`), so harmless case or whitespace differences would otherwise produce false "no user" errors. SQLite's case-sensitive unique index allows case-only duplicates, so an ambiguous match must not pick one silently | Trim only, exact case; exact match as login does; also normalising login and registration (out of scope) |
| "Shared with me" entries show the incomplete-todo count, like the owner's sidebar, loaded within the section's one extra query | The recipient sees at a glance what is still open; same number as the owner sees | No count |
| Terms: **owner** (the user who created the list), **recipient** (a user a list is shared with), **share** (one owner-list-to-recipient grant), **Shared with me** (the recipient's sidebar section) | Settled in the interview. There is no glossary document yet | – |
