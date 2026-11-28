# GitHub autofill — implementation plan

Spec: `docs/superpowers/specs/2026-11-27-github-autofill-design.md` (approved).
Read it first; this plan does not repeat the "why" or the decided behavior
tables, it sequences the work.

**Working rules:** feature branch `feat/github-autofill`; test-first for each
logic task (write the failing test, see it fail, implement, see it pass);
Python stays 3.8-compatible (`typing.Optional/List/Dict/Tuple`); small
conventional commits, one per task, only when Jamie asks to commit.

## Task 0 — Branch and baseline

- `git switch -c feat/github-autofill`
- Record the baseline so later failures are attributable:
  - `uv run pytest`
  - `cd frontend && npm run test && npm run lint`
- If anything already fails, note it in the PR description; don't fix it here.

## Task 1 — Config and dependency

Files: `api/config.py`, `.env.example`, `pyproject.toml`, `uv.lock`.

- `api/config.py`, in the Security block beside `API_TOKEN`:
  `GITHUB_TOKEN: Optional[str] = os.getenv("GITHUB_TOKEN") or None`
- `.env.example`: commented `# GITHUB_TOKEN=` with a one-line note — optional,
  only for private repos / higher GitHub rate limits; never commit a real one.
- `uv add "tomli>=2; python_version < '3.11'"` (already in `uv.lock` behind
  that marker; this makes it a direct dependency).
- Test: extend `tests/test_config_env.py` following its existing pattern —
  unset → `None`, empty string → `None`, set → value.

Commit: `chore: add optional GITHUB_TOKEN config and tomli dependency`

## Task 2 — Pure derivation functions (`api/github.py`)

New module, no network code yet. Tests in `tests/test_github_preview.py`,
written first. Functions (all public, type-hinted, docstrings):

1. `parse_github_url(url: str) -> Tuple[Optional[str], Optional[str]]`
   — move the body of `_parse_github_url` from `api/server.py:1456`.
   Tighten owner/repo to GitHub's charset (`[A-Za-z0-9_.-]+`) so nothing
   else can be interpolated into an API path. Tests: reuse the parametrized
   cases from `tests/test_readme_snapshot.py` plus `https://github.com/a/b/tree/main`
   (→ None, None), `https://github.com/a/..` (→ None, None).
2. `select_manifests(paths: List[str], limit: int = 4) -> List[str]`
   — root or one-level-deep `package.json` / `pyproject.toml` /
   `requirements.txt`; skip dirs per spec; root first, then alphabetical.
   Tests: ContextGrid-shaped tree → `["pyproject.toml", "frontend/package.json"]`;
   `node_modules/x/package.json` and `a/b/package.json` excluded; cap respected.
3. `extract_dependencies(path: str, text: str) -> List[str]`
   — normalized lowercase package names. `package.json`: keys of
   `dependencies` + `devDependencies`. `pyproject.toml` (via
   `tomllib`/`tomli`): `[project].dependencies`, all `[dependency-groups]`
   lists (skip `{include-group = ...}` tables), `[tool.poetry.dependencies]`
   keys minus `python`. `requirements.txt`: skip blanks/comments/`-r`/`-e`
   lines. Strip version specifiers/extras/markers (`fastapi[all]>=0.1; python_version>"3"` → `fastapi`).
   Malformed input → `[]`, never raises. Tests for each format + malformed.
4. `CATALOG` — ordered list of `(package_name, label, category)` with
   category in `backend` / `frontend` / `styling`; examples in the spec.
   Add a `SUBSUMES = {"Next.js": {"React"}, "SvelteKit": {"Svelte"}, "Nuxt": {"Vue"}}` map.
5. `derive_stack(deps: List[str], topics: List[str], languages: Dict[str, int]) -> Tuple[Optional[str], Optional[str]]`
   returns `(stack, source)`:
   catalog matches from deps → drop subsumed → order backend/frontend/styling
   → dedupe → cap 4 → `" + ".join` with source `"manifests"`; else topics
   through the catalog (match package name or label, case-insensitive) →
   `"topics"`; else top-3 languages by bytes → `"languages"`; else `(None, None)`.
   Tests: `["fastapi", "react", "tailwindcss", "vite", "pytest"]` →
   `("FastAPI + React + Tailwind", "manifests")`; Next.js drops React; cap at
   4; topic fallback; language fallback ordering; all empty.
6. `derive_package_manager(paths: List[str]) -> Optional[str]`
   — lockfile table from the spec, root first then one level deep, distinct
   values joined `" + "`; `requirements.txt` only → `pip`; none → `None`.
   Tests: ContextGrid tree → `"uv + npm"`; single pnpm; pip fallback; none.

Commit: `feat: add GitHub stack and package-manager derivation helpers`

## Task 3 — GitHub fetch (`api/github.py`)

- `class GitHubError(Exception)` carrying `status_code: int` and `detail: str`
  (the HTTP status *our* API should return, per the spec's error table).
- `fetch_repo_preview(owner: str, repo: str, token: Optional[str], client: Optional[httpx.Client] = None) -> Dict[str, Optional[str]]`
  - Builds its own `httpx.Client(base_url="https://api.github.com", timeout=15.0)`
    when `client` is None (injectable for tests via `httpx.MockTransport`).
  - Headers: `Accept: application/vnd.github+json`,
    `X-GitHub-Api-Version: 2022-11-28`, `User-Agent: contextgrid`
    (GitHub rejects requests without one), `Authorization: Bearer <token>` if set.
  - Calls in the spec's order: repo → tree → selected manifests (raw media
    type) → `/languages` only if stack needs it.
  - Error mapping for the **repo** call (fatal): 404 → `GitHubError(404, ...)`
    mentioning `GITHUB_TOKEN` for private repos; 401 → `GitHubError(502, ...)`
    "configured GITHUB_TOKEN was rejected"; 403/429 with
    `X-RateLimit-Remaining: 0` → `GitHubError(429, ...)` suggesting a token;
    other 4xx/5xx and `httpx.RequestError` → `GitHubError(502, ...)`.
    Error details must never include the token or request headers.
  - Tree / manifest / languages failures are non-fatal: catch, skip, carry on
    (stack/package manager may end up `None`). Handle `truncated: true` trees
    by using whatever paths came back.
  - Returns the dict matching `GitHubRepoPreview` fields.
- Tests (MockTransport handler routing on `request.url.path`): happy path
  for a ContextGrid-shaped repo; token header present when set and absent
  when not; 404; 401→502; rate limit→429; timeout→502; tree 500 still returns
  name/description/language; manifest 404 falls back to topics.

Commit: `feat: fetch GitHub repo preview with graceful fallbacks`

## Task 4 — Endpoint (`api/models.py`, `api/server.py`)

- `api/models.py`: `GitHubRepoPreview(BaseModel)` with `owner`, `repo`
  (str) and optional `repo_url`, `name`, `description`, `primary_language`,
  `stack`, `stack_source`, `package_manager`. Docstring.
- `api/server.py`:
  - Replace the local `_parse_github_url` definition with
    `from api.github import parse_github_url as _parse_github_url` so the
    README attach route is unchanged.
  - Add beside the README routes:
    `@app.get("/api/github/preview", response_model=GitHubRepoPreview)`
    `def github_preview(url: str = Query(..., min_length=1, max_length=500))` →
    parse (400 if None) → `fetch_repo_preview(owner, repo, config.GITHUB_TOKEN)`
    → `GitHubError` → `HTTPException(e.status_code, e.detail)`. Plain `def`
    (sync), matching the README routes, so FastAPI runs it in a threadpool.
  - Check route order: `/api/github/preview` must be registered before the
    SPA catch-all.
- Tests (use the `api_client` fixture from `tests/conftest.py`; patch
  `api.server.fetch_repo_preview`): 200 shape; 400 for gitlab/garbage URL;
  `GitHubError(429, ...)` → 429 with detail; missing `url` → 422. Re-run
  `tests/test_readme_snapshot.py` and `tests/test_api_auth.py` (the new
  route must require the API token when one is configured).

Commit: `feat: add GET /api/github/preview endpoint`

## Task 5 — Frontend client

Files: `frontend/src/lib/api/types.ts`, `frontend/src/lib/api/endpoints.ts`,
`frontend/src/lib/api/endpoints.test.ts`.

- `types.ts`: `GitHubRepoPreview` interface mirroring the model.
- `endpoints.ts`: `githubPreview: (url: string) => request<GitHubRepoPreview>("/api/github/preview", { query: { url } })`.
- Test in `endpoints.test.ts` following its existing fetch-mock pattern:
  correct path and encoded `url` query.

Commit: folded into Task 6's commit.

## Task 6 — Fetch button in `ProjectForm`

Files: new `frontend/src/lib/githubPreview.ts` (+ `.test.ts`),
`frontend/src/components/forms/ProjectForm.tsx`, `ProjectForm.test.tsx`.

- `lib/githubPreview.ts` — pure, unit-tested:
  `planPreviewFill(current: Partial<ProjectFormValues>, preview: GitHubRepoPreview): Array<[field, value]>`
  — for `name`, `description`, `primary_language`, `stack`,
  `package_manager`: include only if current is empty/whitespace and preview
  value is non-empty. Plus `repo_url`: include the canonical URL only if the
  current value is non-empty and doesn't start with `http://`/`https://`.
  Tests: all empty → 5 fields; typed values kept; null suggestions skipped;
  SSH URL rewritten; https URL untouched.
- `ProjectForm.tsx`:
  - Wrap the Repo URL `Input` in a flex row with a `Button variant="outline" size="sm"`
    labeled "Fetch" (`aria-label="Fetch details from GitHub"`), disabled when
    the field is empty or a fetch is pending; label "Fetching…" while pending.
    Use `form.watch("repo_url")` for the disabled state.
  - Use a TanStack `useMutation` for `api.githubPreview` (matches how the app
    does async calls). On success: apply `planPreviewFill` via
    `form.setValue(field, value, { shouldDirty: true })`, then toast
    `Filled N field(s) from GitHub` or `Nothing to fill — fields already set`.
    On error: toast `(e as Error).message` as `"error"`; don't touch fields.
  - `useToast()` throws outside `ToastProvider`, and the existing
    `ProjectForm.test.tsx` renders bare — add a small `renderForm()` helper
    that wraps in `ToastProvider` and a `QueryClientProvider`, and switch the
    existing tests to it (no assertion changes).
- `ProjectForm.test.tsx` new cases (mock `api.githubPreview`): Fetch disabled
  with empty URL; click fills empty fields and leaves a typed Name; error
  leaves fields unchanged and shows the toast text.

Commit: `feat: autofill project form from GitHub repo URL`

## Task 7 — Verify end to end

- `uv run pytest` — all green, new tests included.
- `cd frontend && npm run test && npm run lint && npm run build`.
- Manual: start the API (`bash start.sh`; check `.env` for the real port)
  and `npm run dev`; open Create project, paste
  `https://github.com/jimjamscott22/contextgrid`, click Fetch. Expect
  name/description/language filled, stack like `FastAPI + React + Tailwind`
  (whatever the catalog yields for the real manifests), package manager
  `uv + npm`. Retry with `git@github.com:jimjamscott22/contextgrid.git`
  → Repo URL becomes the https form; Save succeeds. Try a nonexistent repo →
  error toast, form unchanged.
- If the DB isn't available locally, `curl "localhost:<port>/api/github/preview?url=..."`
  still exercises the endpoint (it doesn't touch the DB); say plainly what
  could not be checked in the UI.
- Update `CLAUDE.md`'s Environment table with `GITHUB_TOKEN` and
  `docs/API.md` with the new endpoint.

Commit: `docs: document GITHUB_TOKEN and GitHub preview endpoint`

## Out of scope (from the spec)

Bulk import, GitLab, CLI flag, sync-after-create, auto README/packages
attach, legacy `web/` UI.
