# GitHub repository browser — specification

**Status** Implemented for the React app · [Implementation plan](github-repositories-plan.md)

From any ContextGrid page, open a searchable A–Z list of your GitHub repositories and follow a link without losing your place in ContextGrid.

## Which repositories appear?

Use the personal account authenticated by the server's existing `GITHUB_TOKEN`. Include all repositories that account owns and the token can read, including public and private repositories, forks and archives. A token restricted to selected repositories can produce a shorter list. The dialog should say “Owned repositories visible to the configured GitHub token.”

Organization repositories, collaborator-only access and GitHub Projects boards are outside this release. Browsing creates no ContextGrid records. Importing or matching projects can follow separately.

## Interaction

1. Select **GitHub repositories** in the top navigation. Open a modal over the current route and focus the search field.
2. Display the title, search field, Refresh and Close controls above a scrollable list. Keep the controls visible at narrow widths and when the list exceeds the viewport. Lock background scrolling.
3. List names in case-insensitive ascending order across all pages. Use the repository ID to break ties. Show a text label for public or private visibility. Each name is a native link to its GitHub page that opens in a new tab. Announce this behavior to screen readers.
4. Filter immediately by case-insensitive substring of the name, ignoring surrounding whitespace. Show the matching and total counts. Clearing search restores the full sorted list. Searching makes no network requests.
5. Keep focus within the dialog. Escape or Close dismisses it and returns focus to the navigation button. Reopening clears search. Following a link leaves the dialog and filter intact in the original tab.

## Data contract

`GET /api/github/repositories` uses the existing ContextGrid API authentication. It accepts no account, token or pagination parameters. A successful response contains the full sorted list. Derive counts from the array length.

```json
{
  "repositories": [
    {
      "id": 101,
      "name": "Alpha",
      "html_url": "https://github.com/example/Alpha",
      "private": false
    },
    {
      "id": 102,
      "name": "beta",
      "html_url": "https://github.com/example/beta",
      "private": true
    }
  ]
}
```

FastAPI calls [List repositories for the authenticated user](https://docs.github.com/en/rest/repos/repos#list-repositories-for-the-authenticated-user) with `affiliation=owner&per_page=100`. Follow GitHub's next-page links until exhausted, deduplicate by ID and sort once. If any page fails, fail the request. Never present a partial result as complete.

## Loading, refresh and recovery

Fetch on first open. TanStack Query keeps the result in browser memory, fresh for five minutes after success. Reopening while fresh reuses it. Reopening after expiry fetches again. Refresh bypasses freshness, retains the search term and disables duplicate requests until completion. Avoid polling and automatic retries.

| Condition | Dialog behavior |
| --- | --- |
| Initial request pending | Show a loading status without an empty message. |
| Successful empty list | Show “No owned repositories found” and suggest checking token access. |
| Filter has no matches | Show “No matches” and a Clear search action. |
| ContextGrid authentication fails (401) | Clear repository data and prompt the user to check ContextGrid access. |
| Missing GitHub token (503) | Explain how to set the server token and restart FastAPI. |
| GitHub rejects credentials or access (403) | Clear results and suggest checking token expiration and repository permissions. |
| Rate limit (429) | Show when to retry if GitHub supplies a retry time. |
| Upstream failure (502), timeout (504) or offline | Offer Retry. On refresh failure, label the previous list as stale. |

For missing configuration, also clear previous results. Use a safe human-readable `detail` string for API errors. Never return raw upstream errors.

## Privacy and deployment

- Use a fine-grained personal access token with read-only repository metadata access for listing. Preserve any additional permissions needed by the existing preview feature. Keep the token on the server, out of client builds, logs and responses.
- Every client with access to this endpoint can see the same private repository names and links. Use a trusted personal deployment. Keep the existing non-loopback `API_TOKEN` requirement and restrict access to the frontend as well, since its shared API token is bundled with the app.
- Send `Cache-Control: no-store`. Do not persist results in local storage, the database or a service worker. Cached names may remain visible until refresh or eviction. Reload the app after changing accounts.

## Release checks

- With 101 distinct repositories and “Alpha” on page two, the list shows 101 entries and “Alpha” precedes “beta” from page one.
- Typing “ BET ” matches “beta”. Activating its link opens the correct HTTPS GitHub URL and preserves the filter in ContextGrid.
- A keyboard user can reach the last link, close the dialog and resume on the original page. On a phone, only the list scrolls.
- Reopening at four minutes uses cached data. Refresh immediately retrieves changes. A failed second page never replaces a complete list with a subset.
- Without a configured GitHub token the rest of ContextGrid remains usable, including public repository preview.
