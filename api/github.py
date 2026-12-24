"""
GitHub repository preview for ContextGrid.

Parses GitHub repo URLs and derives suggested project fields (stack, package
manager) from a repo's file tree, dependency manifests, topics and language
breakdown. The derivation helpers are pure functions so they can be tested
without any network access.
"""

import json
import re
import sys
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import parse_qs, quote, urlsplit
from datetime import datetime, timezone

import httpx

from api.models import GitHubRepository

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - exercised only on Python < 3.11
    import tomli as tomllib


# =========================
# URL parsing
# =========================

# GitHub owner/repo names only ever use this charset; restricting to it means
# nothing else can be interpolated into an api.github.com path.
_NAME = r"[A-Za-z0-9_.-]+"
_HTTPS_RE = re.compile(r"^https?://github\.com/(" + _NAME + r")/(" + _NAME + r"?)(?:\.git)?/?$")
_SSH_RE = re.compile(r"^git@github\.com:(" + _NAME + r")/(" + _NAME + r"?)(?:\.git)?$")


def parse_github_url(url: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Parse a GitHub repository URL into an ``(owner, repo)`` tuple.

    Handles ``https://github.com/owner/repo`` (optionally with ``.git`` or a
    trailing slash) and ``git@github.com:owner/repo(.git)``.

    Returns:
        ``(owner, repo)``, or ``(None, None)`` if the URL is not a GitHub repo URL.
    """
    value = (url or "").strip()
    for pattern in (_HTTPS_RE, _SSH_RE):
        match = pattern.match(value)
        if match:
            owner, repo = match.group(1), match.group(2)
            # Reject "." / ".." so a path segment can never be traversed.
            if set(owner) == {"."} or set(repo) == {"."}:
                return None, None
            return owner, repo
    return None, None


# =========================
# Tree helpers
# =========================

MANIFEST_NAMES = ("package.json", "pyproject.toml", "requirements.txt")

_SKIP_DIRS = {
    "node_modules", "vendor", ".venv", "venv", "dist", "build",
    "examples", "example", "fixtures", "docs",
}


def _is_skipped_dir(name: str) -> bool:
    """Return True for directories whose manifests/lockfiles should be ignored."""
    lowered = name.lower()
    return lowered in _SKIP_DIRS or lowered.startswith("test")


def _shallow_files(paths: List[str]) -> Tuple[List[str], List[str]]:
    """
    Split paths into (root files, one-level-deep files), skipping ignored dirs.

    Both lists are sorted alphabetically.
    """
    root: List[str] = []
    nested: List[str] = []
    for path in paths:
        parts = path.split("/")
        if len(parts) == 1:
            root.append(path)
        elif len(parts) == 2 and not _is_skipped_dir(parts[0]):
            nested.append(path)
    return sorted(root), sorted(nested)


def _basename(path: str) -> str:
    """Return the final segment of a slash-separated path."""
    return path.rsplit("/", 1)[-1]


def select_manifests(paths: List[str], limit: int = 4) -> List[str]:
    """
    Choose which dependency manifests to read from a repo's file paths.

    Only ``package.json``, ``pyproject.toml`` and ``requirements.txt`` at the
    repo root or exactly one directory deep are considered, skipping vendored,
    build, docs, example and test directories. Root manifests come first,
    then nested ones alphabetically, capped at ``limit``.
    """
    root, nested = _shallow_files(paths)
    chosen = [p for p in root + nested if _basename(p) in MANIFEST_NAMES]
    return chosen[:limit]


# =========================
# Dependency extraction
# =========================

_PY_NAME_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def _python_requirement_name(spec: str) -> Optional[str]:
    """Return the normalized package name from a PEP 508 requirement string."""
    match = _PY_NAME_RE.match(spec)
    return match.group(1).lower() if match else None


def _dedupe(names: List[str]) -> List[str]:
    """Remove duplicates while preserving first-seen order."""
    seen: Set[str] = set()
    result: List[str] = []
    for name in names:
        if name not in seen:
            seen.add(name)
            result.append(name)
    return result


def _from_package_json(text: str) -> List[str]:
    """Dependency names from package.json ``dependencies`` + ``devDependencies``."""
    data = json.loads(text)
    if not isinstance(data, dict):
        return []
    names: List[str] = []
    for key in ("dependencies", "devDependencies"):
        section = data.get(key)
        if isinstance(section, dict):
            names.extend(str(name).strip().lower() for name in section)
    return names


def _from_pyproject(text: str) -> List[str]:
    """Dependency names from PEP 621, PEP 735 dependency groups and Poetry tables."""
    data = tomllib.loads(text)
    specs: List[str] = []

    project = data.get("project")
    if isinstance(project, dict) and isinstance(project.get("dependencies"), list):
        specs.extend(s for s in project["dependencies"] if isinstance(s, str))

    groups = data.get("dependency-groups")
    if isinstance(groups, dict):
        for entries in groups.values():
            if isinstance(entries, list):
                # Skip {include-group = "..."} tables; only strings are packages.
                specs.extend(s for s in entries if isinstance(s, str))

    names = [n for n in (_python_requirement_name(s) for s in specs) if n]

    tool = data.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    poetry_deps = poetry.get("dependencies") if isinstance(poetry, dict) else None
    if isinstance(poetry_deps, dict):
        names.extend(
            str(key).lower() for key in poetry_deps if str(key).lower() != "python"
        )
    return names


def _from_requirements(text: str) -> List[str]:
    """Dependency names from a requirements.txt, skipping options and comments."""
    names: List[str] = []
    for raw in text.splitlines():
        line = raw.split(" #", 1)[0].strip()
        if not line or line.startswith("#") or line.startswith("-"):
            continue
        name = _python_requirement_name(line)
        if name:
            names.append(name)
    return names


def extract_dependencies(path: str, text: str) -> List[str]:
    """
    Extract normalized (lowercase) dependency names from a manifest.

    Version specifiers, extras and environment markers are stripped. Malformed
    or unrecognized input yields ``[]``; this function never raises.
    """
    name = _basename(path)
    try:
        if name == "package.json":
            return _dedupe(_from_package_json(text))
        if name == "pyproject.toml":
            return _dedupe(_from_pyproject(text))
        if name == "requirements.txt":
            return _dedupe(_from_requirements(text))
    except Exception:
        return []
    return []


# =========================
# Stack derivation
# =========================

# (package name, display label, category). Frameworks and styling systems only:
# build tools, linters and test libraries are deliberately absent.
CATALOG: List[Tuple[str, str, str]] = [
    # backend
    ("fastapi", "FastAPI", "backend"),
    ("django", "Django", "backend"),
    ("flask", "Flask", "backend"),
    ("litestar", "Litestar", "backend"),
    ("sanic", "Sanic", "backend"),
    ("tornado", "Tornado", "backend"),
    ("streamlit", "Streamlit", "backend"),
    ("express", "Express", "backend"),
    ("fastify", "Fastify", "backend"),
    ("koa", "Koa", "backend"),
    ("@nestjs/core", "NestJS", "backend"),
    ("hono", "Hono", "backend"),
    ("electron", "Electron", "backend"),
    # frontend
    ("next", "Next.js", "frontend"),
    ("nuxt", "Nuxt", "frontend"),
    ("@sveltejs/kit", "SvelteKit", "frontend"),
    ("@remix-run/react", "Remix", "frontend"),
    ("astro", "Astro", "frontend"),
    ("react", "React", "frontend"),
    ("vue", "Vue", "frontend"),
    ("svelte", "Svelte", "frontend"),
    ("solid-js", "Solid", "frontend"),
    ("@angular/core", "Angular", "frontend"),
    ("preact", "Preact", "frontend"),
    ("react-native", "React Native", "frontend"),
    ("htmx.org", "htmx", "frontend"),
    ("alpinejs", "Alpine.js", "frontend"),
    # styling
    ("tailwindcss", "Tailwind", "styling"),
    ("bootstrap", "Bootstrap", "styling"),
    ("@mui/material", "MUI", "styling"),
    ("@chakra-ui/react", "Chakra UI", "styling"),
    ("bulma", "Bulma", "styling"),
    ("styled-components", "styled-components", "styling"),
]

# A meta-framework label implies these library labels, which are then dropped.
SUBSUMES: Dict[str, Set[str]] = {
    "Next.js": {"React"},
    "Remix": {"React"},
    "SvelteKit": {"Svelte"},
    "Nuxt": {"Vue"},
}

_CATEGORY_ORDER = ("backend", "frontend", "styling")
_MAX_STACK_ITEMS = 4


def _ordered_labels(matched: Set[str]) -> List[str]:
    """Catalog labels for matched package names, ordered and capped."""
    entries = [(n, l, c) for n, l, c in CATALOG if n in matched]
    labels = [
        label
        for category in _CATEGORY_ORDER
        for _name, label, cat in entries
        if cat == category
    ]
    present = set(labels)
    dropped: Set[str] = set()
    for meta, libs in SUBSUMES.items():
        if meta in present:
            dropped |= libs
    return _dedupe([l for l in labels if l not in dropped])[:_MAX_STACK_ITEMS]


def _normalize_token(value: str) -> str:
    """Lowercase and strip non-alphanumerics so ``nextjs`` matches ``Next.js``."""
    return re.sub(r"[^a-z0-9]", "", value.lower())


def derive_stack(
    deps: List[str], topics: List[str], languages: Dict[str, int]
) -> Tuple[Optional[str], Optional[str]]:
    """
    Derive a human-readable stack string and where it came from.

    Priority: catalog matches in manifest dependencies (``"manifests"``), then
    GitHub topics matched against catalog names/labels (``"topics"``), then the
    top three languages by bytes (``"languages"``).

    Returns:
        ``(stack, source)``, or ``(None, None)`` when nothing could be derived.
    """
    dep_set = {d.lower() for d in deps}
    labels = _ordered_labels(dep_set)
    if labels:
        return " + ".join(labels), "manifests"

    topic_tokens = {_normalize_token(t) for t in topics if t}
    topic_matches = {
        name
        for name, label, _cat in CATALOG
        if _normalize_token(name) in topic_tokens or _normalize_token(label) in topic_tokens
    }
    labels = _ordered_labels(topic_matches)
    if labels:
        return " + ".join(labels), "topics"

    top = sorted(languages.items(), key=lambda item: item[1], reverse=True)[:3]
    if top:
        return " + ".join(name for name, _bytes in top), "languages"
    return None, None


# =========================
# Package manager derivation
# =========================

LOCKFILES: Dict[str, str] = {
    "pnpm-lock.yaml": "pnpm",
    "yarn.lock": "yarn",
    "package-lock.json": "npm",
    "bun.lockb": "bun",
    "bun.lock": "bun",
    "uv.lock": "uv",
    "poetry.lock": "poetry",
    "Pipfile.lock": "pipenv",
    "Cargo.lock": "cargo",
    "go.sum": "go",
}


def derive_package_manager(paths: List[str]) -> Optional[str]:
    """
    Derive the package manager(s) from lockfile names in a repo tree.

    Lockfiles at the root come first, then those one directory deep; distinct
    managers are joined with ``" + "``. With no lockfile, a ``requirements.txt``
    means ``pip``; otherwise ``None``.
    """
    root, nested = _shallow_files(paths)
    shallow = root + nested
    managers = _dedupe([LOCKFILES[_basename(p)] for p in shallow if _basename(p) in LOCKFILES])
    if managers:
        return " + ".join(managers)
    if any(_basename(p) == "requirements.txt" for p in shallow):
        return "pip"
    return None


# =========================
# GitHub fetch
# =========================

GITHUB_API_BASE = "https://api.github.com"
_GITHUB_TIMEOUT = 15.0
_JSON_ACCEPT = "application/vnd.github+json"
_RAW_ACCEPT = "application/vnd.github.raw"


class GitHubError(Exception):
    """
    A GitHub failure translated into the response our API should return.

    ``status_code`` is the HTTP status for *our* response (not GitHub's) and
    ``detail`` is a human-readable message that never contains the token.
    """

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _headers(token: Optional[str], accept: str = _JSON_ACCEPT) -> Dict[str, str]:
    """Request headers for the GitHub REST API."""
    headers = {
        "Accept": accept,
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "contextgrid",  # GitHub rejects requests without one
    }
    if token:
        headers["Authorization"] = "Bearer " + token
    return headers


def _is_rate_limited(response: httpx.Response) -> bool:
    """
    Tell a rate limit apart from a permission failure.

    GitHub reports some limits as 403, marked by an exhausted quota or a
    ``Retry-After`` header.
    """
    if response.status_code == 429:
        return True
    return response.status_code == 403 and (
        response.headers.get("X-RateLimit-Remaining") == "0"
        or bool(response.headers.get("Retry-After"))
    )


def _repo_error(response: httpx.Response, owner: str, repo: str, token: Optional[str]) -> GitHubError:
    """Map a failed ``GET /repos/{owner}/{repo}`` response to a GitHubError."""
    status = response.status_code
    full_name = owner + "/" + repo
    if status == 404:
        if token:
            hint = "Check the URL, and that the configured GITHUB_TOKEN can access it."
        else:
            hint = "If it is private, set GITHUB_TOKEN in .env."
        return GitHubError(404, "Repository " + full_name + " was not found on GitHub. " + hint)
    if status == 401:
        return GitHubError(
            502,
            "GitHub rejected the configured GITHUB_TOKEN. Fix or remove it in .env.",
        )
    if _is_rate_limited(response):
        return GitHubError(
            429,
            "GitHub rate limit reached. Try again later, or set GITHUB_TOKEN in .env "
            "for a higher limit.",
        )
    return GitHubError(502, "GitHub returned an error (" + str(status) + ") for " + full_name + ".")


def _get_optional(client: httpx.Client, url: str, **kwargs: Any) -> Optional[httpx.Response]:
    """GET that returns None instead of raising for any non-2xx or transport error."""
    try:
        response = client.get(url, **kwargs)
    except httpx.HTTPError:
        return None
    return response if response.is_success else None


def _fetch_preview(client: httpx.Client, owner: str, repo: str, token: Optional[str]) -> Dict[str, Optional[str]]:
    """Run the GitHub calls for a preview using an open client."""
    base = "/repos/" + owner + "/" + repo
    try:
        response = client.get(base, headers=_headers(token))
        # Renamed/transferred repos answer 301/307 with a new api.github.com URL.
        # Follow one hop, and only on the API host, never an arbitrary Location.
        if response.status_code in (301, 302, 307, 308):
            location = response.headers.get("Location", "")
            if not location.startswith(GITHUB_API_BASE + "/"):
                raise GitHubError(502, "GitHub redirected to an unexpected location.")
            response = client.get(location[len(GITHUB_API_BASE):], headers=_headers(token))
    except httpx.HTTPError:
        raise GitHubError(502, "Could not reach GitHub. Check your connection and try again.")
    if not response.is_success:
        raise _repo_error(response, owner, repo, token)
    try:
        info = response.json()
    except ValueError:
        raise GitHubError(502, "GitHub returned an unreadable response.")
    if not isinstance(info, dict):
        raise GitHubError(502, "GitHub returned an unreadable response.")

    # Use the canonical name for follow-up calls (differs after a rename).
    canonical_owner, canonical_repo = parse_github_url(
        "https://github.com/" + str(info.get("full_name") or "")
    )
    if canonical_owner and canonical_repo:
        base = "/repos/" + canonical_owner + "/" + canonical_repo

    branch = info.get("default_branch") or ""
    topics = [t for t in (info.get("topics") or []) if isinstance(t, str)]

    # Tree → paths (non-fatal; a truncated tree just yields fewer paths).
    paths: List[str] = []
    if branch:
        tree_resp = _get_optional(
            client,
            base + "/git/trees/" + quote(branch, safe=""),
            params={"recursive": "1"},
            headers=_headers(token),
        )
        if tree_resp is not None:
            try:
                tree = tree_resp.json().get("tree") or []
                paths = [
                    e["path"] for e in tree
                    if isinstance(e, dict) and e.get("type") == "blob" and isinstance(e.get("path"), str)
                ]
            except (ValueError, AttributeError, TypeError):
                paths = []

    # Manifests → dependency names (each one non-fatal).
    deps: List[str] = []
    for path in select_manifests(paths):
        manifest = _get_optional(
            client,
            base + "/contents/" + quote(path, safe="/"),
            params={"ref": branch},
            headers=_headers(token, _RAW_ACCEPT),
        )
        if manifest is not None:
            deps.extend(extract_dependencies(path, manifest.text))

    stack, source = derive_stack(deps, topics, {})
    if stack is None:
        languages: Dict[str, int] = {}
        lang_resp = _get_optional(client, base + "/languages", headers=_headers(token))
        if lang_resp is not None:
            try:
                data = lang_resp.json()
                if isinstance(data, dict):
                    languages = {
                        str(k): int(v) for k, v in data.items()
                        if isinstance(v, (int, float))
                    }
            except ValueError:
                languages = {}
        stack, source = derive_stack(deps, topics, languages)

    def _text(key: str) -> Optional[str]:
        value = info.get(key)
        return value if isinstance(value, str) and value.strip() else None

    return {
        "owner": owner,
        "repo": repo,
        "repo_url": _text("html_url"),
        "name": _text("name"),
        "description": _text("description"),
        "primary_language": _text("language"),
        "stack": stack,
        "stack_source": source,
        "package_manager": derive_package_manager(paths),
    }


def fetch_repo_preview(
    owner: str,
    repo: str,
    token: Optional[str],
    client: Optional[httpx.Client] = None,
) -> Dict[str, Optional[str]]:
    """
    Fetch suggested project fields for a GitHub repository.

    Only ``api.github.com`` is contacted, with paths built from an already
    validated ``owner``/``repo``. The repo lookup is fatal on failure; the
    tree, manifest and language lookups degrade to ``None`` fields.

    Args:
        owner: Repository owner (as returned by :func:`parse_github_url`).
        repo: Repository name.
        token: Optional GitHub token, sent as a Bearer header when set.
        client: Optional preconfigured client (for tests); one is created otherwise.

    Raises:
        GitHubError: when the repository itself cannot be fetched.
    """
    if client is not None:
        return _fetch_preview(client, owner, repo, token)
    with httpx.Client(base_url=GITHUB_API_BASE, timeout=_GITHUB_TIMEOUT) as own_client:
        return _fetch_preview(own_client, owner, repo, token)


# =========================
# Owned repository listing
# =========================

_REPOSITORIES_URL = GITHUB_API_BASE + "/user/repos"
_REPOSITORY_LINK = re.compile(
    r"https://github\.com/(" + _NAME + r")/(" + _NAME + r")"
)
_PAGE_LINK = re.compile(r'<([^<>]+)>;\s*rel="([^"\s]+)"')


def _listing_error(response: httpx.Response) -> GitHubError:
    """Translate listing failures without exposing any upstream body or header."""
    status = response.status_code
    retry_after = response.headers.get("Retry-After", "")
    remaining = response.headers.get("X-RateLimit-Remaining")
    if _is_rate_limited(response):
        detail = "GitHub rate limit reached."
        if re.fullmatch(r"[0-9]{1,10}", retry_after):
            detail += f" Retry after {int(retry_after)} seconds."
        elif remaining == "0":
            reset = response.headers.get("X-RateLimit-Reset", "")
            if re.fullmatch(r"[0-9]{1,10}", reset):
                retry_time = datetime.fromtimestamp(int(reset), timezone.utc)
                detail += f" Retry after {retry_time:%Y-%m-%d %H:%M:%S UTC}."
        return GitHubError(429, detail)
    if status in (401, 403):
        return GitHubError(403, "GitHub denied access. Check GITHUB_TOKEN expiration and repository permissions.")
    return GitHubError(502, "GitHub could not return the owned repository list. Try again.")


def _next_repository_page(response: httpx.Response, seen: Set[int]) -> Optional[int]:
    """Validate GitHub pagination and return only the next positive page number."""
    link = response.headers.get("Link")
    if not link:
        return None

    error = GitHubError(502, "GitHub returned invalid repository pagination.")
    next_page: Optional[int] = None
    for part in link.split(","):
        match = _PAGE_LINK.fullmatch(part.strip())
        if not match:
            raise error
        destination, relation = match.groups()
        if relation != "next":
            continue
        try:
            parsed = urlsplit(destination)
            params = parse_qs(parsed.query, strict_parsing=True, keep_blank_values=True)
        except ValueError:
            raise error from None
        if (
            parsed.scheme != "https"
            or parsed.netloc != "api.github.com"
            or parsed.path != "/user/repos"
            or parsed.fragment
            or set(params) - {"page", "affiliation", "per_page"}
            or params.get("affiliation", ["owner"]) != ["owner"]
            or params.get("per_page", ["100"]) != ["100"]
        ):
            raise error
        values = params.get("page", [])
        if len(values) != 1 or not re.fullmatch(r"[1-9][0-9]{0,9}", values[0]):
            raise error
        page = int(values[0])
        if next_page is not None or page in seen or page != max(seen) + 1:
            raise error
        next_page = page
    return next_page


def _repository_from_json(value: Any) -> GitHubRepository:
    """Validate required listing fields and their canonical GitHub link."""
    error = GitHubError(502, "GitHub returned invalid repository data.")
    if not isinstance(value, dict):
        raise error
    repo_id = value.get("id")
    name = value.get("name")
    url = value.get("html_url")
    private = value.get("private")
    if (
        type(repo_id) is not int or repo_id <= 0
        or not isinstance(name, str)
        or not isinstance(url, str)
        or type(private) is not bool
    ):
        raise error
    match = _REPOSITORY_LINK.fullmatch(url)
    if not match or match.group(2) != name or any(
        set(segment) == {"."} for segment in match.groups()
    ):
        raise error
    return GitHubRepository(id=repo_id, name=name, html_url=url, private=private)


async def fetch_owned_repositories(token: Optional[str]) -> List[GitHubRepository]:
    """Retrieve all owned repositories visible to the server's GitHub token.

    A failed or malformed page fails the complete listing. Credentials are only
    sent to the fixed GitHub endpoint and redirects are never followed.
    """
    if not token:
        raise GitHubError(503, "Set GITHUB_TOKEN on the server and restart FastAPI to browse repositories.")
    repositories: Dict[int, GitHubRepository] = {}
    seen: Set[int] = set()
    page: Optional[int] = 1
    async with httpx.AsyncClient(timeout=_GITHUB_TIMEOUT, follow_redirects=False) as client:
        while page is not None:
            seen.add(page)
            try:
                response = await client.get(
                    _REPOSITORIES_URL,
                    params={"affiliation": "owner", "per_page": 100, "page": page},
                    headers=_headers(token),
                )
            except httpx.TimeoutException:
                raise GitHubError(504, "GitHub timed out. Try again.") from None
            except httpx.RequestError:
                raise GitHubError(502, "Could not reach GitHub. Try again.") from None
            if not response.is_success:
                raise _listing_error(response)
            try:
                rows = response.json()
            except ValueError:
                raise GitHubError(502, "GitHub returned invalid repository data.") from None
            if not isinstance(rows, list):
                raise GitHubError(502, "GitHub returned invalid repository data.")
            for row in rows:
                repository = _repository_from_json(row)
                repositories.setdefault(repository.id, repository)
            page = _next_repository_page(response, seen)
    return sorted(repositories.values(), key=lambda row: (row.name.casefold(), row.id))
