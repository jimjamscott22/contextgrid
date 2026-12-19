# GitHub repository browser — feature ideas

This companion to the [specification](github-repositories-spec.md) and [implementation plan](github-repositories-plan.md) covers nine features. Three are already planned for the first release. The other six are proposals for later releases.

## In the first-release specification

| Feature | Expected behavior |
| --- | --- |
| Live search | Filter by repository name as the user types. Ignore case and surrounding spaces, update the result count immediately and restore the list when the search is cleared. |
| Visibility indicators | Label each repository **Public** or **Private** in text so users can check visibility before sharing a link. |
| Manual refresh | Fetch the latest list on demand, even within the five-minute cache window. Keep the current search term and show when the refresh finishes or fails. |

## Proposed browsing improvements

### A–Z grouping

Add a heading for each initial letter in the sorted list. Group uppercase and lowercase initials together and place names starting with numbers or punctuation under **#**. Hide empty groups as search results change.

### Language indicators

Show GitHub’s primary language beside each repository, such as Python or TypeScript. Include the nullable `language` field in the list response so the browser can display it without a separate request per repository. Omit the label when GitHub reports no language.

### Copy URL

Add a **Copy URL** button beside each repository link. Copy the HTTPS repository URL without opening a new tab. Announce success to screen readers. If clipboard access fails, show the selectable URL for manual copying.

### Archived filter

Include the `archived` flag in the list response and mark archived repositories in the dialog. Keep **Show archived** on by default so the initial list remains complete. Turning it off hides archived entries without clearing the search. Update headings and counts after applying both filters.

## Proposed ContextGrid integration

### Tracked indicator

Show **Tracked** with a link to the existing ContextGrid project when its repository URL matches. Compare the GitHub owner and repository name across HTTPS and SSH formats, ignoring case and a trailing `.git`. Two repositories with the same name under different owners must remain distinct.

If the tracking lookup fails, show that tracking status is unavailable. Avoid offering a duplicate import based on a failed lookup.

### Import into ContextGrid

Offer **Add to ContextGrid** for untracked repositories. Open the existing project form and prefill the repository name and URL. Use the GitHub preview to suggest a description and primary language when available. Let the user review and edit the fields before saving.

Recheck for an existing match before creating the project. After a successful save, replace the import action with **Tracked** and link to the new project. Cancelling leaves the project list unchanged. Import creates a local project record and makes no changes on GitHub.
