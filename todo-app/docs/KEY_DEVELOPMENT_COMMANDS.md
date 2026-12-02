# Key Development Commands

<!-- Keep commands up to date as the project evolves.
     For monorepos: add a section per sub-project with its own commands.

     Two ways a command silently lies about a green check, both worth care
     because these rows run unattended inside a story's execution:
     - Config discovery is relative to the working directory. A row that only
       works from one directory says so; otherwise write it to run from the
       project root.
     - These rows execute in the host's shell, including PowerShell and CMD on
       Windows. Keep POSIX-only idioms (`$(...)`, backticks, `2>/dev/null`,
       shell globs) out of them, or the row fails for reasons unrelated to the
       code. -->

All commands run from the project root (`todo-app/`): `pyproject.toml` (pytest config: `pythonpath = ["src"]`, `testpaths = ["tests"]`) and `uv.lock` are discovered relative to it.

## Running the Application
<!-- List commands to start the application in development mode. -->
| Command | Description |
|---------|-------------|
| `uv sync` | Install dependencies from `uv.lock` (includes pytest and httpx) |
| `uv run uvicorn app.main:app --reload` | Start development server with auto-reload |
| `./run.sh` | POSIX/bash only: `uv sync`, then start uvicorn with `--reload --host 0.0.0.0` |

Application URL: `http://localhost:8000` (demo login: `demo@example.com` / `demo123`)

## Code Quality (Formatting, Linting, Type Checking)
<!-- Commands to run after each task to ensure code quality. -->
| Command | Description |
|---------|-------------|
| `—`  | Format code – none configured (no formatter declared in `pyproject.toml`) |
| `—`  | Lint and type-check – none configured (no linter or type checker declared) |

## Testing
<!-- Two tiers, because a per-story run and an end-of-run gate are not the same
     run. Both rows are required: a reader that finds no tiers has to guess what
     is heavy, which is what the tiering exists to stop.
     Keep `{file}` and `{test}` literal in the run-one-test row – the executor
     substitutes them to execute a single proof target; the separator between
     them is whatever this project's runner takes. -->
| Tier | Command | Description |
|------|---------|-------------|
| fast | `uv run pytest -q` | Once per story – the whole suite (63 tests, ~1 s); there is no separate slow tier |
| full | `uv run pytest -q` | End of run – same command as `fast`; no separate integration, E2E, or performance suites exist |
| run one test | `uv run pytest {file}::{test}` | One test, by file and name (class-scoped tests: `{test}` is `Class::test_name`) |

## Build & Deployment
<!-- Commands for building and deploying the application. -->
| Command | Description |
|---------|-------------|
| `—`  | Production build – none configured (hatchling wheel backend is declared, but no build step is used; the app runs from source) |
| `—`  | Deploy – none configured (educational app, not for production) |
