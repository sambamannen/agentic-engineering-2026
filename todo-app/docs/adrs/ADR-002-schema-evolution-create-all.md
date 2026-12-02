# ADR-002: Schema changes recreate the database; no migrations

## Status
Accepted

## Context
`init_db()` builds the tables with `Base.metadata.create_all` at startup (`src/app/database.py`, `src/app/main.py` lifespan). `create_all` creates missing tables but never alters an existing one. So the first feature that adds or changes a column will fail with `no such column` against an existing `./todo.db`. The database holds only per-participant local data, and `seed_demo_data()` recreates the demo user and two lists on every start.

Proportionality (`docs/PRODUCT.md`): a course prototype, a handful of users, one local process, course maintainers. Standing non-goals: no new services, no external infrastructure, no config surface.

## Decision
Keep `create_all` and add no migration tool. A feature that changes the schema states in its FIS that `todo.db` must be deleted. The next start recreates the tables and reseeds the demo data. Tests are unaffected because they use a fresh in-memory database per test.

## Consequences
- Easier: a schema change is a model edit only. There are no migration files, no extra dependency, and no extra step in each feature.
- Harder: participants lose their own local rows whenever the schema changes. A participant who forgets to delete `todo.db` gets a `no such column` error at runtime (the `SQLAlchemyError` handler renders a 500 fragment) until they do.

**Reversal**: two-way door. Alembic can be adopted later with a baseline migration generated from the current models. This is needed only once data must survive upgrades, which would also change the Stage in `docs/PRODUCT.md`.

## Alternatives Considered
1. **Alembic migrations**: rejected. It preserves local data across upgrades, but adds tooling and a step to every schema-touching feature, and a prototype with disposable data doesn't need that.
2. **Hand-written `ALTER TABLE` checks in `init_db`**: rejected. They are fragile in SQLite (limited `ALTER` support) and pile up with each change.
3. **Floor option – extend what exists (`create_all` + recreate the file)**: chosen, see Decision.

## Implementation Notes
- No code change now.
- A FIS that touches `src/app/database.py` models includes "delete `todo.db` before running the app" in its verification steps. `docs/KEY_DEVELOPMENT_COMMANDS.md` can carry `rm todo.db` as the reset command.

## Project Compliance
Follows the prototype stage and the no-new-infrastructure non-goal in `docs/PRODUCT.md`, and the Still Current "Schema management – `create_all`, no migrations" line.

## References
- `docs/decisions-discovered.md`: Still Current "Schema management"
- `docs/DECISIONS.md`
