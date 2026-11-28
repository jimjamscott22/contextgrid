# Project Guidelines

## Code Style
- **Python 3.10+** — use `from typing import Optional, List, Dict, Tuple` (not PEP 585 built-ins like `list[str]`)
- **PEP 8** — follow manually, no linter or formatter configured
- **Type hints & Docstrings** — required on all public functions/classes
- **Naming**: Classes: `PascalCase`, Functions/methods: `snake_case`, Constants: `UPPER_SNAKE_CASE`, Private: `_prefix`.
- **CLI Commands**: Handlers named `cmd_<name>(args) -> int` returning `0` (success) or `1` (error). Output to stdout, errors to stderr.
- **Pydantic**: Use `Field(pattern=...)` for enum strings. Inherit from `ProjectBase`.

## Architecture
- **Dual-Mode CLI**: Auto-selects based on `USE_API` environment variable:
  - `API Mode` (`USE_API=true`): CLI → HTTP → FastAPI → MySQL (default port 8003, overridden to 8000 via `.env`)
  - `Direct Mode` (`USE_API=false`): CLI → DB backend directly
- **Database Abstraction**: `DatabaseBackend` ABC in `src/db.py` wraps a single MySQL/MariaDB implementation (used by both Direct mode and, via `api/db.py`, the API server). `src/models.py` uses either API or Direct mode based on config.
- **Web UI**: Two coexisting frontends, both consuming the same FastAPI:
  - **Legacy Jinja2 SSR** in `web/` on port 8081 (read-focused, edits via CLI).
  - **React SPA** in `frontend/` (Vite + React + TS + Tailwind + TanStack Query). Dev: `npm run dev` on port 5173 (proxies `/api/*` to 8003). Prod: `bash scripts/build_frontend.sh` builds `frontend/dist/`, then `api/server.py` serves the SPA from `/` with a catch-all fallback to `index.html` for client-side routes. The SPA supports full editing (Kanban drag-drop, inline forms, optimistic mutations).

## Build and Test
- **Dependencies**: Use **`uv`** (not pip/poetry). Run scripts via `uv run`. 
  - Install: `uv sync`, Add: `uv add <package>`
- **Test**: `uv run pytest` (all DB calls are mocked; no live database required).
  - Tests live in `tests/` and cover CLI parsing, Pydantic model validation, API endpoints, middleware, security, and project-type consistency.

## Conventions
**File search**
- For any file search or grep in the current git-indexed directory, use 'fff' tools. 
**Database**: 
  - Always use parameterized queries, NO f-strings for user data.
  - Use context managers for DB connection management.
- **Git workflow**: 
  - Use feature branches, no direct push to `main`. 
  - Conventional commits (`feat:`, `fix:`, `refactor:`, `docs:`).

## References
- See `README.md` for setup.
- See `API.md` for REST endpoints.
- See `IMPLEMENTATION_SUMMARY.md` and `MIGRATION_SUMMARY.md` for arch/DB migration context.
- See `ROADMAP.md` and `FUTURE_FEATURES.md` for planned features.
