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
from typing import Dict, List, Optional, Set, Tuple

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
