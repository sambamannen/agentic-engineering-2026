# Decisions
> Status: Discovered – requires validation by team

<!-- One Current ADRs row per ADR, keyed on its ID; the `andthen:decide` skill writes them.
     Status: Proposed | Accepted | Deprecated. A superseded row moves to Superseded; a rejected
     ADR leaves the index, and its file keeps the record. -->

## Current ADRs

| ID | Title | Status | Scope |
|----|-------|--------|-------|

None: there is no `docs/adrs/` directory and no ADR-shaped file in the tree. The only recorded decision is a product one in `docs/PRODUCT.md` (Decisions Log: "Lists are private to their owner"), reflected under Authorization below.

## Superseded

<!-- Never delete a superseded row: its lineage tells agents why the code is shaped as it is. -->

| Prior Decision | Superseded By | Notes |
|----------------|---------------|-------|
| Reorder lists and todos with up/down buttons (`README.md` Features) | Drag-and-drop reordering with SortableJS (`src/app/static/js/app.js`, `POST /api/lists/reorder`, `POST /api/todos/{id}/reorder`) | No up/down controls exist in the templates; the README line is stale or the requirement changed (GAP-D11). Inferred from doc/code drift, no history to confirm (single commit). Medium confidence |

## Still Current

<!-- Load-bearing choices that don't warrant an ADR, one bullet each:
     `- **<Topic>**: <decision + brief rationale>`. State each as it holds now, rewriting or
     deleting it when a later choice changes it; promote a contested one to an ADR. -->

- **Language and web framework**: Python `>=3.11` with FastAPI, served by Uvicorn as one ASGI app `app.main:app` – Evidence: `pyproject.toml`, `src/app/main.py`, `run.sh`
- **Rendering model – HTML over the wire**: Every endpoint, including `/api/*`, returns Jinja2 HTML (full pages or fragments) or an empty response with `HX-*` headers; there is no JSON API – Evidence: `src/app/routes/*.py` (`TemplateResponse`, `HX-Redirect`), `src/app/templates/partials/`
- **Front-end stack without a build step**: HTMX 2.0.4 for requests and swaps, Shoelace 2.19.1 Web Components for UI, SortableJS 1.15.6 for drag-and-drop, all from public CDNs at pinned versions, plus one plain global-function script and one stylesheet – Evidence: `src/app/templates/base.html`, `src/app/static/js/app.js`, `src/app/static/css/styles.css`
- **Cross-region UI updates via out-of-band swaps**: Fragments that change the sidebar count carry an `hx-swap-oob` span instead of the client refetching; navigation after create/delete uses `HX-Redirect` – Evidence: `src/app/templates/partials/todo_item_with_oob.html`, `src/app/templates/partials/todo_deleted_oob.html`, `src/app/routes/todo_lists.py`
- **Template environment per router**: Each route module builds its own `Jinja2Templates(directory="src/app/templates")` and re-registers the `utils` helpers as globals (copied in `pages.py`, `todo_lists.py`, `todos.py`; `main.py` and `auth.py` have none) – Evidence: `src/app/routes/*.py`, `src/app/main.py`
- **Persistence – SQLite through SQLAlchemy ORM**: One local file `./todo.db`, `NullPool`, `check_same_thread=False`, SQLAlchemy 2.x used through the legacy `Query` API and `declarative_base` – Evidence: `src/app/database.py`
- **Schema management – `create_all`, no migrations**: Tables are created at startup; schema changes need the database file recreated – Evidence: `src/app/database.py` (`init_db`), `src/app/main.py` (`lifespan`)
- **Data model shape**: Three tables `users` → `todo_lists` → `todos`, UUID4 strings as primary keys, integer `position` columns for user-defined order with composite `(owner, position)` indexes, `created_at`/`updated_at` timestamps – Evidence: `src/app/database.py`
- **Cascades in the ORM, not the database**: Deletes cascade through `cascade="all, delete-orphan"`; the `ondelete="CASCADE"` clauses are not enforced because SQLite foreign keys are never enabled – Evidence: `src/app/database.py`, `tests/test_integration.py::test_delete_user_cascades_to_lists_and_todos`
- **Time handling**: Audit timestamps and `completed_at` are taken as aware UTC (`utc_now`) and stored in naive `DateTime` columns; due dates are naive calendar days compared with the server's local date – Evidence: `src/app/database.py` (`utc_now`), `src/app/routes/todos.py`, `src/app/utils.py`
- **Authentication – own email and password, plain text**: Credentials stored and compared in plain text, deliberately, as an educational simplification – Evidence: `src/app/database.py` (comment "Plain text - educational only!"), `src/app/routes/auth.py`, `README.md` (Educational Notice)
- **Sessions – in-memory dict with a cookie**: UUID4 session ids in a module-level dict, 1-hour fixed expiry, `httponly` `samesite=lax` cookie; lost on restart, single process only – Evidence: `src/app/core/deps.py`
- **Auth enforcement split by route kind**: `/api/*` routes depend on `get_current_user_id`, whose `401` a global handler turns into a login redirect; page routes read the cookie with `get_session` and redirect to `/login?next=<path>` themselves – Evidence: `src/app/core/deps.py`, `src/app/main.py` (`unauthorized_handler`), `src/app/routes/pages.py`
- **Authorization – per-user ownership checked in every route**: Lists filtered by `TodoList.user_id`; todos authorized through their parent list (`_verify_list_access`). No roles, no sharing, matching the product decision that lists are private – Evidence: `src/app/routes/todo_lists.py`, `src/app/routes/todos.py`, `docs/PRODUCT.md` (Non-Goals, Decisions Log)
- **Module boundaries**: `src/` layout with package `app`; one router per resource (`auth`, `pages`, `todo_lists`, `todos`) with pages at `/` and `/app/...`, fragments under `/api/...`, auth posts under `/auth/...`; all ORM models and DB wiring in `database.py`; auth dependencies in `core/deps.py`; template helpers in `utils.py`; Pydantic schemas in `models/` unused by routes – Evidence: `src/app/`, `src/app/main.py` (`include_router`), `CLAUDE.md` (Conventions)
- **Input validation inline in routes**: Handlers take `Annotated[..., Form()]` fields and validate them by hand (trim, required, max length, priority allow-list, date parse), returning the error fragment; the Pydantic schemas in `src/app/models/` carry overlapping but different rules and are used only by `tests/test_models.py`. Whether the schemas are leftovers or an unfinished move is open (requirements GAP-D05) – Evidence: `src/app/routes/auth.py`, `src/app/routes/todo_lists.py`, `src/app/routes/todos.py`, `src/app/models/*.py`, `tests/test_models.py`
- **Error convention for HTMX**: Validation errors return an `sl-alert` fragment with status `200` so HTMX swaps it in; `401` becomes a login redirect (`HX-Redirect` or `302`); `SQLAlchemyError` becomes a `500` fragment – Evidence: `src/app/main.py`, `src/app/templates/partials/error.html`, `tests/test_auth.py`
- **Environment and packaging tooling**: uv manages dependencies and the lockfile; hatchling builds the wheel from `src/app` – Evidence: `pyproject.toml`, `uv.lock`, `run.sh`
- **Test tooling**: pytest with FastAPI `TestClient`, a fresh in-memory SQLite per test via a `get_db` override; pytest and httpx are runtime dependencies on purpose "for workshop simplicity". No browser or E2E tests – Evidence: `pyproject.toml` (NOTE comment), `tests/conftest.py`
- **No code-quality tooling or app CI**: No formatter, linter, type checker or coverage tool is configured, and no CI runs the app's tests; the repository's only workflow publishes the course guide to GitHub Pages, and the repo-level `check.py` runs `uv run pytest -q` as a local setup check – Evidence: `pyproject.toml`, absence of tool config files, `../.github/workflows/pages.yml`, `../check.py`
- **Deployment topology – single local process**: One Uvicorn process started from the project root (relative paths for templates, static files and the database), `--reload` on `0.0.0.0`, port 8000; no app container image, no config or environment variables, no production deployment. The repository's dev container (Python 3.13, uv) is a development environment that forwards port 8000, not a deployment target – Evidence: `run.sh`, `README.md`, `src/app/database.py` (`DATABASE_URL` hard-coded), `../.devcontainer/devcontainer.json`
- **Demo data seeded at startup**: A demo user with two lists is created idempotently on every start so the app is usable immediately – Evidence: `src/app/main.py` (`seed_demo_data`), `src/app/templates/login.html` (pre-filled credentials)

## Pending

<!-- Decisions under discussion, not yet accepted. -->
