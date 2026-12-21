# GitHub repository browser — implementation plan

**Status** Implemented and verified · [Feature specification and API contract](github-repositories-spec.md)

Deliver a read-only repository browser in the React navbar. Reuse FastAPI, HTTPX, TanStack Query and the existing Radix dialog wrapper. No schema migration, new dependency, CLI change or legacy web change is planned.

## 1. Retrieve owned repositories

- [x] Start with mocked HTTPX tests in `tests/test_github_repositories.py`. Cover empty results, a full 100-item page followed by another page, duplicate IDs, mixed case, private entries, archives and forks. Put the alphabetically first name on the last page.
- [x] Extend `api/github.py` with a typed async listing function. Reuse the GitHub request conventions and `config.GITHUB_TOKEN` from `api/config.py`. Keep token-free public previews working. Avoid calling the preview or file-tree routines for each row.
- [x] Request `https://api.github.com/user/repos?affiliation=owner&per_page=100` with a bounded timeout. Read the next page number from each validated Link header and rebuild the request against the fixed endpoint. Reject unexpected destinations, redirects and repeated pages before forwarding credentials.
- [x] Validate required fields and canonical HTTPS GitHub repository links. Deduplicate by numeric ID, then sort by `(name.casefold(), id)`. Treat malformed data or a later page failure as an error for the entire operation.

**Checkpoint** A mocked multi-page response produces one ordered list. The request count equals the page count and no repository contents are fetched.

## 2. Expose the FastAPI endpoint

- [x] Define repository and list response models in `api/models.py` using the four fields in the spec. Register `GET /api/github/repositories` in `api/server.py` before the SPA fallback. Apply the existing bearer middleware and disable HTTP caching.
- [x] Check for missing configuration before contacting GitHub. Map errors using the spec. Distinguish GitHub rate-limit responses from ordinary 403 errors using rate-limit and retry headers. Reserve 401 for ContextGrid authentication.
- [x] Exercise the route with mocked GitHub responses. Check status codes, response shape, retry hints, absent credentials, invalid pagination, timeouts and redaction of a sentinel token in logs and response bodies. Verify failed ContextGrid authentication makes zero upstream requests.

**Checkpoint** The route passes its contract tests and `tests/test_github_preview.py` still passes.

## 3. Connect the React client

- [x] Add response types, an endpoint helper and a stable query key in `frontend/src/lib/api/{types,endpoints,keys}.ts`. Use the shared client and its cancellation signal. Keep GitHub credentials out of query keys and browser requests.
- [x] Enable the query only while open. Set `staleTime` to 300,000 ms and retain inactive results for at least that long. Disable automatic retries, focus and reconnect refetches. On each open, fetch if absent or stale. Wire Refresh and Retry to explicit refetch.
- [x] Clear sensitive cached results on authentication, access or configuration errors. Keep prior results visibly marked as stale on transient failures. Test these transitions with mocked requests and a controlled clock.

**Checkpoint** Opening twice within five minutes triggers one call. Refresh or reopening after expiry triggers a new call.

## 4. Build the dialog

- [x] Add an accessible trigger in `frontend/src/components/layout/Navbar.tsx`. Render a controlled `GitHubDialog.tsx` alongside it using `components/ui/Dialog.tsx`. Verify focus restoration explicitly because the button sits outside the dialog root.
- [x] Constrain the dialog to the viewport. Keep the heading and controls fixed within it and put the list in a shrinking flex child with vertical overflow. Allow long names to wrap.
- [x] Filter the ordered results locally. Render counts, visibility labels, loading and recovery states, and anchors with `target="_blank"` and `rel="noopener noreferrer"`. Use repository IDs as React keys.
- [x] Add Vitest coverage for filtering, link attributes, counts, empty states, refresh and error recovery. Check the keyboard and mobile scenarios from the spec in a browser.

**Checkpoint** Search, scrolling and opening a repository preserve the current ContextGrid route and do not edit a project.

## 5. Verify and release

Run from the repository root after implementation.

```sh
uv run pytest
cd frontend
npm test -- --run
npm run build
```

- [x] Complete every [release check](github-repositories-spec.md#release-checks). Use mocked fixtures for pagination and failure cases. For an optional live check on a trusted machine, compare the dialog against the token owner's accessible repositories without recording private names.
- [x] Update [API documentation](API.md) and the [setup guide](../README.md) with the route, token scope, shared visibility warning and restart instructions. Explain that a selected-repository token may omit new private repositories.

**Rollback:** Revert the feature changes and redeploy the previous frontend and API together. Leave the existing preview token configuration intact. No data cleanup is required.

**Verification:** The complete backend suite (366 tests), frontend suite (150 tests), TypeScript lint and production build passed. Chromium verified the 101-repository dialog, keyboard focus, new-tab navigation, refresh and failure recovery at desktop (1440 × 900), tablet (640 × 740) and mobile (360 × 740) sizes using mocked repository data. The live public preview returned 200 without a token; repository listing returned 503 as designed. The optional authenticated live check requires a configured token and remains unrun.
