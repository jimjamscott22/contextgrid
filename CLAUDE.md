# ContextGrid

Local-first personal project tracker. FastAPI backend + dual frontend (React SPA + legacy Jinja2 SSR).

## Conventions
**File search**
- For any file search or grep in the current git-indexed directory, use 'fff' tools. 
**Database**: 
  - Always use parameterized queries, NO f-strings for user data.
  - Use context managers for DB connection management.

## Commands

### API Server
```bash
# Windows
start.bat
# Linux/Mac
bash start.sh
# Direct
uv run uvicorn api.server:app --host 127.0.0.1 --port 8003
```

### Frontend (React SPA)
```bash
cd frontend
npm run dev        # Dev server on :5173, proxies /api/* to :8003
npm run build      # Type-check + Vite build → frontend/dist/
npm run lint       # tsc -b --noEmit only (no ESLint configured)
npm run test       # Vitest unit tests
npm run test:watch # Vitest watch mode
```

### Build for Production
```bash
bash scripts/build_frontend.sh   # npm install + npm run build
# Then serve via API server — SPA served from /, /api/* untouched
```

### Dependencies & CLI
```bash
uv sync                  # Install all deps
uv add <package>         # Add a dependency
uv run python src/main.py <cmd>   # Run CLI
python cg.py <cmd>                # Shortcut: root-level CLI entry point
```

### Tests
```bash
uv run pytest                       # Python unit/security tests
cd frontend && npm run test         # Frontend unit tests (Vitest)
```

## Architecture

**Dual-Mode Backend** — controlled by `USE_API` env var:
- `USE_API=true` (default): CLI → HTTP → FastAPI → MySQL/MariaDB
- `USE_API=false`: CLI → DB directly (MySQL/MariaDB)

**Dual Frontend** — both consume the same FastAPI:
- `frontend/` — React SPA (Vite + TS + Tailwind + TanStack Query + dnd-kit). Full editing, Kanban drag-drop, optimistic mutations.
- `web/` — Legacy Jinja2 SSR on :8081. Read-focused; edits via CLI only.

**Key entry points:**
- `api/server.py` — FastAPI app (serves SPA in prod via catch-all to `index.html`)
- `api/db.py` / `api/models.py` — API-layer DB and Pydantic models
- `src/db.py` — `DatabaseBackend` ABC (MySQL/MariaDB implementation)
- `src/models.py` — mode-switching models (API or Direct based on config)
- `src/cli.py` — CLI handlers (`cmd_<name>(args) -> int`)
- `frontend/src/App.tsx` — React router root
- `api/middleware.py` — `RequestTimingMiddleware` logs every request's duration; WARNs if it exceeds `SLOW_REQUEST_MS`

## Environment

Copy `.env.example` → `.env`:

| Variable | Purpose | Default |
|----------|---------|---------|
| `API_HOST` | Server bind host | `127.0.0.1` |
| `API_PORT` | Server port | `8003` (code default; check your local `.env` — it may override this) |
| `USE_API` | Backend mode | `true` |
| `DB_HOST/PORT/NAME/USER/PASSWORD` | MySQL connection | — |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | Connection pool | 5 / 10 |
| `ALLOWED_ORIGINS` | Browser origins allowed to read (CORS) and write (comma-separated) | localhost and 127.0.0.1, dev + prod ports |
| `ALLOWED_HOSTS` | Extra hostnames accepted besides localhost and IPs (comma-separated) | unset |
| `MAX_UPLOAD_BYTES` | Max screenshot upload size | 10 MB |
| `MAX_README_BYTES` | Max README snapshot size | 1 MB |
| `SLOW_REQUEST_MS` | Threshold for slow-request WARN logs | 200 |
| `GITHUB_TOKEN` | Optional; required for owned GitHub repository browsing and private previews / higher rate limits. Server-side only | unset |

## Code Style

- **Python 3.10+**: use `from typing import Optional, List, Dict` — not PEP 585 `list[str]`
- Type hints + docstrings required on all public functions/classes
- CLI handlers: `cmd_<name>(args) -> int`, return `0` success / `1` error; stdout for output, stderr for errors
- Pydantic models inherit from `ProjectBase`; use `Field(pattern=...)` for enum strings
- Always parameterized queries — no f-strings with user data
- Use context managers for DB connections

## Git Workflow

- Feature branches only — no direct push to `main`
- Conventional commits: `feat:`, `fix:`, `refactor:`, `docs:`

## Gotchas

- `.env` is gitignored and per-developer — its `API_PORT` may not match `.env.example` or the code default (`8003`); always check the actual local `.env` rather than assuming
- `scripts/build_frontend.sh` must be run before the API server can serve the SPA in production
- `web/` (Jinja2) runs on :8081 separately from the API — it's not built, just served by its own process
- `RequestTimingMiddleware` logs every request at INFO and escalates to WARNING past `SLOW_REQUEST_MS` (default 200ms) — expect WARNING-level noise in logs under load, it's not necessarily an error
