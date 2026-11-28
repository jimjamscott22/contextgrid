# Autofill project fields from a GitHub repo URL — design

## Intent and why

When creating a project, Jamie retypes details GitHub already knows. The
busywork is specifically **primary language, stack, and description**.
This feature lets them paste a GitHub repo URL into the project form, click
**Fetch**, and have those fields (plus name and package manager) filled in
for review before saving. Their repos are mostly public; a few are private.

Success: adding a typical public repo means paste URL → Fetch → set the
personal fields (status, scope, group, learning goal) → Save, with the
fetched stack reading the way Jamie would have typed it
(e.g. `FastAPI + React + Tailwind`).

## Goals

- A **Fetch** button beside the Repo URL field in `ProjectForm`
  (`frontend/src/components/forms/ProjectForm.tsx`) that fills, **only where
  currently empty**: `name`, `description`, `primary_language`, `stack`,
  `package_manager`.
- Works for public repos with zero setup; works for private repos when an
  optional `GITHUB_TOKEN` is set in `.env`.
- Stack is derived from dependency manifests, falling back to GitHub topics,
  then to the language breakdown.

## Non-goals

- Bulk import / auto-discovery of all of a user's repos.
- GitLab, Bitbucket, or self-hosted Git.
- CLI support (`cg add --from-github`) — the endpoint makes this cheap later.
- Keeping projects synced with GitHub after creation.
- Auto-attaching the README snapshot or populating the Packages panel on
  create (existing actions cover these; possible follow-up).
- Changes to the legacy Jinja UI in `web/`.

## Anti-goals (failure even if it "works")

- Overwriting anything the user already typed.
- Saving a project without the user reviewing the fetched values.
- Exposing `GITHUB_TOKEN` to the browser, logs, or error messages.
- The server fetching arbitrary user-supplied URLs (SSRF): only
  `api.github.com` is ever contacted, built from a parsed owner/repo.

## Constraints

- Python code must stay 3.8-compatible per `pyproject.toml`
  (`typing.Optional/List/Dict`, not PEP 585). Runtime today is 3.14.
- Follow existing API patterns in `api/server.py` (`HTTPException`, Pydantic
  response models in `api/models.py`) and config patterns in `api/config.py`.
- Frontend: react-hook-form + zod form, API calls through
  `frontend/src/lib/api/endpoints.ts` `request<T>()`, toasts via
  `components/Toast`.
- Unauthenticated GitHub REST limit is 60 requests/hour per IP; a fetch
  should use ≤ ~6 requests in the common case.

## Approaches considered

1. **Backend preview endpoint (chosen).** A read-only endpoint returns
   suggested values; the form fills empty fields. Reuses `_parse_github_url`
   and `httpx`; token stays server-side; stack logic is pure Python and
   unit-testable; reusable by the CLI later. Cost: touches backend and
   frontend.
2. **Frontend-only, browser calls GitHub.** No backend change, but a
   private-repo token would have to be a `VITE_` variable baked into the
   public bundle, URL parsing would be duplicated in TS, and the CLI could
   not reuse it. Rejected.
3. **Create directly from a URL** (`POST /api/projects` with only
   `repo_url`). Fastest, but skips the review step, so wrong stack guesses
   get saved silently. Rejected.

Jamie picked **1**, and asked to include package manager detection.

## Decided design

### Backend

**Config** (`api/config.py`, `.env.example`): add
`GITHUB_TOKEN: Optional[str] = os.getenv("GITHUB_TOKEN") or None`, documented
as optional ("needed only for private repos or higher rate limits"). When
set, send `Authorization: Bearer <token>`; never log it or echo it.

**Endpoint:** `GET /api/github/preview?url=<repo url>` → `GitHubRepoPreview`
(new Pydantic model in `api/models.py`), all suggestion fields optional:

| Field | Source |
|---|---|
| `owner`, `repo` | parsed URL |
| `repo_url` | `html_url` from GitHub (canonical form) |
| `name` | repo `name` |
| `description` | repo `description` |
| `primary_language` | repo `language` |
| `stack` | derived (below) |
| `stack_source` | `"manifests"`, `"topics"`, `"languages"`, or `null` |
| `package_manager` | derived from lockfiles (below) |

It writes nothing to the database. It is covered by the existing API token
middleware like other `/api/*` routes.

**GitHub calls** (REST, `https://api.github.com`, `Accept:
application/vnd.github+json`, shared timeout like the README fetch):

1. `GET /repos/{owner}/{repo}` — name, description, language, topics,
   default_branch, html_url.
2. `GET /repos/{owner}/{repo}/git/trees/{default_branch}?recursive=1` —
   file paths for lockfile and manifest discovery.
3. For each selected manifest: `GET /repos/{owner}/{repo}/contents/{path}?ref={default_branch}`
   with `Accept: application/vnd.github.raw` (works with the token for
   private repos, unlike raw.githubusercontent.com).
4. Only if stack falls back to languages: `GET /repos/{owner}/{repo}/languages`.

**Manifest selection:** consider paths at the repo root or exactly one
directory deep (so `frontend/package.json` in a repo like ContextGrid is
found), skipping `node_modules/`, `vendor/`, `.venv/`, `dist/`, `build/`,
and example/fixture dirs (`examples/`, `test*/`, `docs/`). Recognized
manifests: `package.json`, `pyproject.toml`, `requirements.txt`. Read at
most 4 manifests, root ones first.

**Stack derivation (in priority order):**

1. **Manifests:** collect dependency names (`package.json` `dependencies` +
   `devDependencies`; `pyproject.toml` `[project].dependencies`,
   `[dependency-groups]`, and `[tool.poetry.dependencies]`;
   `requirements.txt` lines). Match against a curated catalog mapping
   package name → display label, e.g. `fastapi→FastAPI`, `django→Django`,
   `flask→Flask`, `next→Next.js`, `react→React`, `vue→Vue`,
   `@sveltejs/kit→SvelteKit`, `express→Express`, `electron→Electron`,
   `tailwindcss→Tailwind`. Catalog covers frameworks and styling systems,
   **not** build tools, linters, or test libraries (so no Vite, ESLint,
   pytest). Order labels backend → frontend → styling, dedupe, cap at 4,
   join with `" + "`. When a meta-framework subsumes a library, drop the
   library (Next.js present → omit React).
2. **Topics:** if no catalog match, map GitHub topics through the same
   catalog (case-insensitive on name/label); if any match, use them.
3. **Languages:** otherwise, the top up to 3 languages by bytes from
   `/languages`, joined with `" + "` (e.g. `Python + TypeScript`).

Parse TOML with `tomllib` when available, else `tomli`; add
`tomli>=2; python_version < "3.11"` to `pyproject.toml` dependencies.
Malformed manifests are skipped, not fatal.

**Package manager derivation:** from lockfile names in the tree (root
first, then one level deep): `pnpm-lock.yaml→pnpm`, `yarn.lock→yarn`,
`package-lock.json→npm`, `bun.lockb`/`bun.lock→bun`, `uv.lock→uv`,
`poetry.lock→poetry`, `Pipfile.lock→pipenv`, `Cargo.lock→cargo`,
`go.sum→go`. If none, `requirements.txt` present → `pip`. If several
ecosystems are detected, join distinct values with `" + "` in root-first
order (ContextGrid → `uv + npm`); the field is free text, max 100 chars.

**Errors** (all `HTTPException` with a human-readable `detail`):

| Case | Status |
|---|---|
| URL not parseable as a GitHub repo | 400 |
| Repo not found (or private with no/insufficient token) | 404, detail mentions `GITHUB_TOKEN` for private repos |
| GitHub rate limit (403/429 with `X-RateLimit-Remaining: 0`) | 429, detail suggests setting `GITHUB_TOKEN` |
| `GITHUB_TOKEN` set but rejected (GitHub 401) | 502, detail says the configured `GITHUB_TOKEN` was rejected and to fix or remove it |
| GitHub unreachable / timeout / 5xx | 502 |

*Builder-check call (Claude's):* a rejected token fails loudly rather than
silently retrying without it — a silent fallback would hide the
misconfiguration until a private repo fails. GitHub's 401 is never passed
through as 401, so it can't be confused with the app's own API-token 401.

Failures in steps 2–4 degrade gracefully: return the repo fields and
whatever stack/package manager could be derived (possibly `null`).

**Code location:** put GitHub fetching and derivation in a new module
(e.g. `api/github.py`) with pure functions for stack and package-manager
derivation so they can be tested without HTTP; move or import
`_parse_github_url` so both the README attach and the preview use one
parser. The route itself lives in `api/server.py` beside the README routes.

### Frontend

- `endpoints.ts`: `githubPreview(url)` → `GitHubRepoPreview` (type in
  `types.ts`).
- `ProjectForm`: a **Fetch** button inside/beside the Repo URL field,
  disabled when the field is empty or a fetch is in flight (show a spinner
  or "Fetching…"). On success, for each of `name`, `description`,
  `primary_language`, `stack`, `package_manager`: call
  `setValue(field, value, { shouldDirty: true })` only if the current value
  is empty/whitespace and the suggestion is non-null. Then toast e.g.
  "Filled 4 fields from GitHub" (or "Nothing to fill — fields already set").
  On error, toast the API `detail`; leave the form untouched.
- **Repo URL normalization** *(builder-check call, Claude's)*: if the typed
  Repo URL is not http(s) (e.g. `git@github.com:owner/repo.git`), replace it
  with the returned canonical `repo_url`, since the save-time validator
  (`_validate_http_scheme` in `api/models.py`) would otherwise reject it.
  An http(s) value the user typed is left as-is. This is the one exception to
  "fill only empty fields": it's the same repo, rewritten to a savable form.
- Available in both create (`routes/Projects.tsx`) and edit
  (`routes/ProjectDetail.tsx`) since `ProjectForm` is shared; the
  fill-empty rule makes it safe in edit mode.

### Tests

- **pytest** (`tests/test_github_preview.py`): stack derivation (catalog
  matching, ordering, Next.js-subsumes-React, cap, topic fallback, language
  fallback), package-manager derivation (single, multi-ecosystem, pip
  fallback, none), manifest selection (depth, skipped dirs, cap), and the
  endpoint via FastAPI `TestClient` with GitHub HTTP mocked (success,
  400, 404, rate limit, partial failure). Assert the token is sent when set
  and absent from responses.
- **Vitest** (`ProjectForm.test.tsx`): Fetch fills only empty fields,
  leaves typed values intact, and shows an error toast without changing
  fields on failure (mock `api.githubPreview`); an SSH-form Repo URL is
  rewritten to the canonical https URL while an https one is untouched.
- pytest also covers the rejected-token (GitHub 401 → 502) case.

## Left to the builder

- Exact catalog contents beyond the examples, within the stated principles.
- Button styling/placement details and spinner choice, matching existing
  `Button`/`Input` components.
- Whether to share one `httpx.Client` per request or per call.
- Exact toast wording.
