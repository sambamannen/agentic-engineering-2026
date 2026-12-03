# Project Learnings

<!-- Traps only, one bullet each: `- **<title>** – <trap + fix>`. Admit a trap only if the code
     and git history don't carry it, it outlives the current initiative, and a frontier model
     doesn't know it or it was made here more than once anyway; an initiative-only trap goes in
     that initiative's PRD, plan, or FIS. Where a lint rule, type, or test could catch the trap,
     the fix names that check, because a red check is enforced and a bullet is not. Before
     appending, check for a reworded duplicate. Delete an entry once a check encodes it. -->

## Testing

- **Tests see uncommitted writes** – `conftest.py`'s `client` shares the test's `db_session`, so a write the route never commits is still visible to the test, and a mutation dropping `db.commit()` passes. Roll the session back before reading (as the `first_opened` helper in `tests/test_sharing.py` does), so the test sees only what the request committed.
- **A "nothing changed" assertion that cannot fail** – when the seeded value equals what a wrong write would store (a list at position 0 posted at index 0), the test passes with the guard removed. Seed a value the faulty write would change, and confirm by removing the guard once and watching the test go red.

## HTMX and front end

- **A button inside a form leaks the form's fields** – htmx includes the enclosing form's values in a non-GET request, so an `hx-delete` button inside the Share form sent the half-typed email in the DELETE query string. Put `hx-params="none"` on such buttons and assert it in a test (see `TestRevokeLeaveControls`).
- **`htmx:afterRequest` on a form fires for its children too** – a handler on a form runs for every request bubbling from elements inside it (a Revoke button cleared the Share email). Check `event.detail.elt === this` before acting.
- **Status code cannot tell success from a validation error** – validation errors return the error partial with 200 (ADR-001), so client code cannot branch on status; recognise success by the response's markup, or send an `HX-Trigger` header.
- **`initButtonHandlers` stacks listeners** – `app.js` re-binds click listeners on every `htmx:afterSwap`, so a header button gains one more listener per swap and one click can fire several requests. A new button that sends a request needs a delegated listener on `document`, not this pattern.

## SQLAlchemy

- **A commit inside a read route reloads everything** – `db.commit()` expires every object the route already loaded, so the template lazy-loads them again (a recipient's repeat page open went from 11 to 19 queries). Commit only when the write changed a row, and pin the query count with a `before_cursor_execute` listener as the "Shared with me" one-statement test in `tests/test_sharing.py` does.
