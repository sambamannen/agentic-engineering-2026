# ToDo app

`todo-app/` is the brownfield FastAPI app you build on across the labs. The repo-root `CLAUDE.md` covers the AndThen workflow; this app's `README.md` covers how to run it and the test command.

Project-specific guidelines – tech stack, architecture, coding conventions – are deliberately not pre-written here. The project document Index and key development commands come from `/andthen:init` (lab F1), which also offers more (role agents, critical rules, `describe`, project documents) when you want that structure: structure is sized to the work, not a fixture you inherit.

## Project Document Index

Read a document whole when its trigger matches, because a search misses the trap or settled decision you didn't suspect.
When you append, prune stale entries; split a document still too long into shards beside it, each with a pointer line in the original, and open a shard only when the task names its topic.
Skills cite entries by name, so keep names stable.

Create a missing document and its entry here from `project-document-templates.md` when that file is loaded, else through a subagent that invokes the `andthen:init` skill with `seed <name>`.

- **Decisions** – `docs/DECISIONS.md`: ADR index and Still Current notes. Read before proposing or changing a design or architecture choice; settled decisions are not relitigated without new evidence.
- **ADRs** – `docs/adrs/`. Read the ADR a decision cites before revisiting it; add one per new decision.
- **Learnings** – `docs/LEARNINGS.md`. Read at task start; add a bullet when bitten by a non-obvious failure.

## Conventions

Observed in the code as of this writing; where the code is inconsistent, that is noted rather than resolved.

### File organization
- `src/app/main.py`: app factory, lifespan (`init_db` + demo seed), router includes, global exception handlers. New routers must be added to `app.include_router(...)` here.
- `src/app/database.py`: engine, `SessionLocal`, `get_db`, and **all SQLAlchemy ORM models** (`User`, `TodoList`, `Todo`). Models are not in `models/`.
- `src/app/models/*.py`: Pydantic request schemas (`TodoCreate`, `TodoListUpdate`, `RegisterRequest`, ...). **Routes do not use them** – only `tests/test_models.py` does. Routes take `Annotated[..., Form()]` params and re-validate inline (see `routes/todos.py`), so rules are duplicated (e.g. 200-char title, `low|medium|high` priority).
- `src/app/core/deps.py`: in-memory session store + auth dependencies (`get_current_user_id`, `get_optional_user_id`), cookie helpers, `is_htmx_request`.
- `src/app/routes/<resource>.py`: one `APIRouter` per resource. `pages.py` renders full pages (`/`, `/login`, `/app`, `/app/lists/{id}`); `auth.py` is `/auth/*`; JSON-free HTMX endpoints live under `/api/<resource>` (`todo_lists.py` -> `/api/lists`, `todos.py` -> `/api/todos`).
- `src/app/utils.py`: pure helpers also exposed as Jinja globals.
- Templates: full pages in `templates/*.html` extend `base.html` (blocks `title`, `head`, `body`, `scripts`); HTMX fragments in `templates/partials/`. OOB variants are separate partials (`todo_item_with_oob.html`, `todo_deleted_oob.html`).
- Static: single `static/css/styles.css` and `static/js/app.js`; no build step. HTMX, Shoelace, SortableJS come from CDNs in `base.html`.

### Naming
- Modules/functions `snake_case`; route handlers are verb_noun (`create_todo`, `toggle_todo`, `reorder_lists`, `login_page`). Module-private helpers use a leading underscore (`_verify_list_access`, `_get_list_todo_count`).
- Pydantic schemas `<Entity>Create` / `<Entity>Update`; ORM table names plural snake_case; IDs are UUID strings (`String(36)`, `generate_uuid`).
- Partials named after the entity/fragment (`todo_item.html`, `sidebar_lists.html`). DOM ids are kebab-case with entity id: `todo-{{ id }}`, `list-{{ id }}`, `list-{{ id }}-count`.
- CSS: kebab-case BEM-less classes prefixed by area (`.list-item`, `.todo-actions`, `.auth-card`); theme tokens as `--color-*` custom properties, dark mode via `.sl-theme-dark`. JS: plain global `camelCase` functions (`openEditTodoDialog`, `confirmDeleteList`), no modules.

### Routes and HTMX responses
- Every route file creates its own `templates = Jinja2Templates(directory="src/app/templates")` and re-registers the `utils` globals (copy-pasted in `pages.py`, `todo_lists.py`, `todos.py`). Follow it in new route files that render partials using those helpers.
- Handlers are `async def`, `response_class=HTMLResponse`, and return `templates.TemplateResponse(request=request, name=..., context=...)` – keyword args only.
- Auth: API routes take `user_id: Annotated[str, Depends(get_current_user_id)]`; DB via `db: Session = Depends(get_db)` (not `Annotated`). Page routes instead call `get_session(session_id)` from a `Cookie()` param and redirect to `/login?next=...`.
- Ownership is checked by filtering on `TodoList.user_id == user_id` (todos via `_verify_list_access`). Todos: missing -> 404, not owned -> 403. Lists filter id and owner in one query, so another user's list is a 404; `reorder_lists` silently skips ids the user does not own.
- Navigation after mutations uses the `HX-Redirect` header; sidebar counts update via `hx-swap-oob` spans.
- Queries use legacy `db.query(...).filter(...).first()/.all()`, ordered by `position`; new items get `max(position) + 1`.

### Error handling and validation
- User-facing errors render `partials/error.html` (an `sl-alert`) with `context={"error": "..."}`. Validation failures return it with **status 200** (so HTMX swaps it in); not-found uses 404, forbidden 403.
- Inconsistency: `delete_todo`, `reorder_todo` and `delete_list` return bare `Response(status_code=404/403)` without the partial.
- Auth routes validate email with `EmailStr._validate(email)` inside a broad `except Exception`, not via the Pydantic schemas.
- Global handlers in `main.py`: `SQLAlchemyError` -> error partial with 500; 401 (raised as `HTTPException` by `get_current_user_id`) -> 302 redirect to `/login?next=<path>`, or for HTMX requests a 401 with `HX-Redirect`. For `/api/*` paths `next` is forced to `/app`. Tests rely on unauthenticated `/api/*` returning 302.
- Client side, `app.js` shows a generic toast on `htmx:responseError`.
- Invalid input is sometimes silently coerced (bad priority -> `"low"`, unparseable `due_date` keeps old value).

### Logging
- None. No `logging` module or `print` in `src/`; only `console.error` in `app.js`. Do not assume a logger exists.

### Testing
- `uv run pytest` (`pythonpath = ["src"]`, so import as `app.*`). Tests in `tests/test_<area>.py`, grouped in `class Test<Area>:` with one-line docstrings `"""Test ..."""`.
- Fixtures in `tests/conftest.py`: `db_session` (fresh in-memory SQLite per test, `StaticPool`), `client` (overrides `get_db`, clears `sessions`), `test_user`, `authenticated_client` (sets `session_id` cookie via `create_session`), `test_list`, `test_todo`.
- Route tests post form data (`data={...}`), assert `status_code` plus bytes in `response.content` (`b"required" in response.content`) and/or re-query the DB (`db_session.refresh(obj)`). Use `follow_redirects=False` to assert redirects (`response.headers["location"]`); for HTMX navigation check `response.headers["HX-Redirect"]`.
- Cross-user access tests create a second `User`, call `create_session` and set the cookie on `client` manually (see `tests/test_todos.py::TestTodoAccess`). Pure helpers are tested with `SimpleNamespace` stand-ins (`tests/test_utils.py`).

### Code style
- No formatter/linter config in `pyproject.toml`; code reads as Black-style (4-space, double quotes, trailing commas, ~88-100 cols). Imports grouped stdlib / third-party / `app.*`, absolute `from app.x import y`.
- Module docstring on every non-empty module; one-line docstrings on functions/handlers, except `generate_uuid`/`utc_now` in `database.py` and Pydantic validators. Pydantic/ORM classes have none.
- Type hints on helpers and params; route handlers omit return types. Mixed `Optional[str]` (`deps.py`, `pages.py`, `models/`) and `str | None` (`todos.py`, `todo_lists.py`, `auth.py`, `utils.py`) across files, each file consistent.
- Inconsistency: `auth.py` has a public helper `is_safe_redirect` (no underscore) and imports `is_htmx_request` and `ValidationError` without using them; `logout` names its `get_optional_user_id` parameter `session_id` although it receives a user id, and reads the cookie directly instead.
- Local imports inside functions occur (`main.py` 401 handler, `conftest.py` fixtures). `__init__.py` files are empty; no `__all__`.
- Passwords are stored plain text and sessions are in memory – intentional for the course, flagged in comments.
