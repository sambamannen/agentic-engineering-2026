# ADR-001: Inline route validation is the one rule set

## Status
Accepted

## Context
Input is validated in two places with different rules. Route handlers take `Annotated[..., Form()]` fields and validate them by hand: trim, required, max length, priority allow-list, date parse. A failure returns `partials/error.html` with status 200 so HTMX swaps it in (`src/app/routes/auth.py`, `todo_lists.py`, `todos.py`). The Pydantic schemas in `src/app/models/` (`TodoCreate`, `TodoListUpdate`, `RegisterRequest`, ...) have overlapping but different rules: a color pattern, login password `min_length=1`, and a `TodoUpdate` that allows `is_completed` and `position`. No route imports them; only `tests/test_models.py` uses them (requirements GAP-D05). Each new feature has to pick a side, and the two sets keep drifting apart.

Proportionality (`docs/PRODUCT.md`): a course prototype, one local process, course maintainers.

## Decision
The inline validation in route handlers is the project's only validation layer. New routes validate their `Form()` fields inline, the way existing routes do, and return the error fragment with status 200. The Pydantic schemas in `src/app/models/` are leftovers to be retired, not a layer to build on.

## Consequences
- Easier: there is one place to read and change a rule, namely the code that actually runs, and route tests cover it. The HTMX error convention stays as it is.
- Harder: rules shared by create and update handlers are repeated in each handler (for example the 200-char title and `low|medium|high` priority), and there is no declarative schema to read them from. A shared helper in the route module can factor these out when the repetition hurts.
- Until the cleanup lands, `src/app/models/` and `tests/test_models.py` stay in the tree and must not be read as the rules the app enforces.

**Reversal**: two-way door. Moving to schemas later takes Pydantic form models in each route plus a `RequestValidationError` handler that keeps the 200-fragment convention. That is a mechanical migration with no data impact.

## Alternatives Considered
1. **Pydantic schemas become the layer** (`Annotated[Model, Form()]`): rejected. It needs a custom `RequestValidationError` handler to keep the 200 error-fragment convention, and a migration story across every route, all to get declarative rules a prototype of this size doesn't need.
2. **Floor option – do nothing (keep both)**: rejected. One rule set removes the drift and ends the "which side?" question for every new feature, at the cost of a small cleanup.

## Implementation Notes
- A cleanup story, planned through `andthen:plan` or `andthen:implement-fix`, deletes `src/app/models/` and `tests/test_models.py`, after first checking whether any rule there is missing from the routes and should move inline.
- Update the `## Conventions` section of `CLAUDE.md` and `docs/ARCHITECTURE.md` (Pydantic models row) when the cleanup lands.

## Project Compliance
Matches the existing route conventions in `CLAUDE.md` (inline `Form()` validation, error partial with status 200) and adds no machinery, as fits the prototype stage in `docs/PRODUCT.md`.

## References
- `docs/requirements-discovered.md` GAP-D05
- `docs/decisions-discovered.md`: Still Current "Input validation inline in routes"
- `docs/DECISIONS.md`
