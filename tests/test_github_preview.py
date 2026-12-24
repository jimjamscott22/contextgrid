"""Tests for GitHub repo preview: URL parsing, derivation helpers, fetch, endpoint."""

import json
from typing import Callable, Dict, List, Optional

import httpx
import pytest

from api.github import (
    CATALOG,
    derive_package_manager,
    derive_stack,
    extract_dependencies,
    parse_github_url,
    select_manifests,
)


# =========================
# parse_github_url
# =========================

@pytest.mark.parametrize("url,expected", [
    ("https://github.com/owner/repo", ("owner", "repo")),
    ("https://github.com/owner/repo.git", ("owner", "repo")),
    ("https://github.com/owner/repo/", ("owner", "repo")),
    ("git@github.com:owner/repo.git", ("owner", "repo")),
    ("git@github.com:owner/repo", ("owner", "repo")),
    ("https://github.com/jimjamscott22/contextgrid", ("jimjamscott22", "contextgrid")),
    ("  https://github.com/a-b/c_d.e  ", ("a-b", "c_d.e")),
    ("https://gitlab.com/owner/repo", (None, None)),
    ("not-a-url", (None, None)),
    ("", (None, None)),
    ("https://github.com/a/b/tree/main", (None, None)),
    ("https://github.com/a/..", (None, None)),
    ("https://github.com/../b", (None, None)),
    ("https://github.com/a/b?x=1", (None, None)),
    ("https://github.com/a%2Fb/c", (None, None)),
])
def test_parse_github_url(url, expected):
    assert parse_github_url(url) == expected


# =========================
# select_manifests
# =========================

CONTEXTGRID_TREE = [
    "pyproject.toml",
    "uv.lock",
    "README.md",
    "api/server.py",
    "frontend/package.json",
    "frontend/package-lock.json",
    "frontend/src/App.tsx",
    "web/templates/base.html",
]


def test_select_manifests_contextgrid_shape():
    assert select_manifests(CONTEXTGRID_TREE) == ["pyproject.toml", "frontend/package.json"]


def test_select_manifests_skips_deep_and_vendored_dirs():
    paths = [
        "node_modules/x/package.json",
        "node_modules/package.json",
        "a/b/package.json",
        "vendor/requirements.txt",
        ".venv/pyproject.toml",
        "dist/package.json",
        "build/package.json",
        "examples/package.json",
        "tests/requirements.txt",
        "test/package.json",
        "docs/requirements.txt",
        "package.json",
    ]
    assert select_manifests(paths) == ["package.json"]


def test_select_manifests_root_first_then_alphabetical_and_capped():
    paths = [
        "zeta/package.json",
        "alpha/pyproject.toml",
        "beta/requirements.txt",
        "requirements.txt",
        "gamma/package.json",
        "package.json",
    ]
    assert select_manifests(paths) == [
        "package.json",
        "requirements.txt",
        "alpha/pyproject.toml",
        "beta/requirements.txt",
    ]
    assert select_manifests(paths, limit=2) == ["package.json", "requirements.txt"]


def test_select_manifests_ignores_unrecognized_names():
    assert select_manifests(["Cargo.toml", "setup.py", "go.mod"]) == []


# =========================
# extract_dependencies
# =========================

def test_extract_package_json():
    text = json.dumps({
        "dependencies": {"react": "^19", "@tanstack/react-query": "^5"},
        "devDependencies": {"Vite": "^6", "tailwindcss": "^4"},
        "peerDependencies": {"ignored": "1"},
    })
    assert sorted(extract_dependencies("frontend/package.json", text)) == [
        "@tanstack/react-query", "react", "tailwindcss", "vite",
    ]


def test_extract_pyproject_project_and_groups():
    text = """
[project]
name = "x"
dependencies = [
  "fastapi[all]>=0.1; python_version>'3'",
  "uvicorn[standard]>=0.24.0",
  "tomli>=2; python_version < '3.11'",
]

[dependency-groups]
dev = ["pytest>=8", {include-group = "lint"}]
lint = ["Ruff==0.1"]
"""
    assert sorted(extract_dependencies("pyproject.toml", text)) == [
        "fastapi", "pytest", "ruff", "tomli", "uvicorn",
    ]


def test_extract_pyproject_poetry():
    text = """
[tool.poetry.dependencies]
python = "^3.10"
Django = "^5"
celery = {version = "^5", extras = ["redis"]}
"""
    assert sorted(extract_dependencies("svc/pyproject.toml", text)) == ["celery", "django"]


def test_extract_requirements_txt():
    text = """
# comment
flask==3.0  # web
-r other.txt
-e git+https://example.com/x.git#egg=x
--index-url https://example.com

SQLAlchemy[asyncio]>=2; python_version >= "3.8"
requests
"""
    assert extract_dependencies("requirements.txt", text) == ["flask", "sqlalchemy", "requests"]


@pytest.mark.parametrize("path,text", [
    ("package.json", "{not json"),
    ("package.json", "[1, 2]"),
    ("package.json", json.dumps({"dependencies": ["react"]})),
    ("pyproject.toml", "[project\nbroken"),
    ("pyproject.toml", "[project]\ndependencies = 'fastapi'"),
    ("unknown.txt", "fastapi"),
])
def test_extract_malformed_returns_empty(path, text):
    assert extract_dependencies(path, text) == []


# =========================
# CATALOG / derive_stack
# =========================

def test_catalog_categories_valid_and_excludes_tooling():
    names = {name for name, _label, _cat in CATALOG}
    assert all(cat in ("backend", "frontend", "styling") for _n, _l, cat in CATALOG)
    for tool in ("vite", "eslint", "pytest", "typescript", "webpack"):
        assert tool not in names


def test_derive_stack_from_manifests():
    deps = ["fastapi", "react", "tailwindcss", "vite", "pytest"]
    assert derive_stack(deps, [], {}) == ("FastAPI + React + Tailwind", "manifests")


def test_derive_stack_orders_backend_frontend_styling():
    deps = ["tailwindcss", "react", "express"]
    assert derive_stack(deps, [], {}) == ("Express + React + Tailwind", "manifests")


def test_derive_stack_next_subsumes_react_and_dedupes():
    deps = ["next", "react", "react", "react-dom"]
    assert derive_stack(deps, [], {}) == ("Next.js", "manifests")


def test_derive_stack_caps_at_four():
    deps = ["django", "flask", "fastapi", "vue", "tailwindcss"]
    stack, source = derive_stack(deps, [], {})
    assert source == "manifests"
    assert stack is not None and len(stack.split(" + ")) == 4


def test_derive_stack_topic_fallback():
    assert derive_stack(["pytest"], ["Django", "tailwind", "cli"], {"Python": 10}) == (
        "Django + Tailwind", "topics",
    )


def test_derive_stack_language_fallback_ordered_by_bytes():
    languages = {"CSS": 50, "Python": 900, "TypeScript": 400, "HTML": 10}
    assert derive_stack([], ["cli"], languages) == ("Python + TypeScript + CSS", "languages")


def test_derive_stack_all_empty():
    assert derive_stack([], [], {}) == (None, None)


# =========================
# derive_package_manager
# =========================

def test_package_manager_contextgrid():
    assert derive_package_manager(CONTEXTGRID_TREE) == "uv + npm"


def test_package_manager_single_pnpm():
    assert derive_package_manager(["package.json", "pnpm-lock.yaml"]) == "pnpm"


def test_package_manager_root_first_then_nested():
    paths = ["web/yarn.lock", "Cargo.lock", "deep/a/poetry.lock"]
    assert derive_package_manager(paths) == "cargo + yarn"


def test_package_manager_dedupes():
    assert derive_package_manager(["bun.lockb", "bun.lock", "app/bun.lock"]) == "bun"


def test_package_manager_pip_fallback():
    assert derive_package_manager(["requirements.txt", "app.py"]) == "pip"


def test_package_manager_none():
    assert derive_package_manager(["README.md"]) is None


def test_package_manager_ignores_node_modules():
    assert derive_package_manager(["node_modules/package-lock.json"]) is None


# =========================
# fetch_repo_preview (GitHub HTTP mocked)
# =========================

from api.github import GitHubError, fetch_repo_preview  # noqa: E402

REPO_JSON = {
    "name": "contextgrid",
    "description": "Local-first project tracker",
    "language": "Python",
    "topics": ["fastapi", "react"],
    "default_branch": "main",
    "html_url": "https://github.com/jimjamscott22/contextgrid",
}

TREE_JSON = {
    "truncated": False,
    "tree": [{"path": p, "type": "blob"} for p in CONTEXTGRID_TREE]
    + [{"path": "frontend", "type": "tree"}],
}

PYPROJECT = '[project]\nname = "contextgrid"\ndependencies = ["fastapi>=0.1", "pytest"]\n'
PACKAGE_JSON = json.dumps({
    "dependencies": {"react": "^19"},
    "devDependencies": {"tailwindcss": "^4", "vite": "^6"},
})

BASE = "/repos/jimjamscott22/contextgrid"


def _make_client(
    overrides: Optional[Dict[str, Callable[[httpx.Request], httpx.Response]]] = None,
    seen: Optional[List[httpx.Request]] = None,
) -> httpx.Client:
    """httpx client whose transport serves a ContextGrid-shaped repo."""
    routes: Dict[str, Callable[[httpx.Request], httpx.Response]] = {
        BASE: lambda r: httpx.Response(200, json=REPO_JSON),
        BASE + "/git/trees/main": lambda r: httpx.Response(200, json=TREE_JSON),
        BASE + "/contents/pyproject.toml": lambda r: httpx.Response(200, text=PYPROJECT),
        BASE + "/contents/frontend/package.json": lambda r: httpx.Response(200, text=PACKAGE_JSON),
        BASE + "/languages": lambda r: httpx.Response(200, json={"Python": 100, "TypeScript": 50}),
    }
    routes.update(overrides or {})

    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        route = routes.get(request.url.path)
        if route is None:
            return httpx.Response(404, json={"message": "Not Found"})
        return route(request)

    return httpx.Client(transport=httpx.MockTransport(handler), base_url="https://api.github.com")


def test_fetch_happy_path():
    seen: List[httpx.Request] = []
    result = fetch_repo_preview("jimjamscott22", "contextgrid", None, client=_make_client(seen=seen))
    assert result == {
        "owner": "jimjamscott22",
        "repo": "contextgrid",
        "repo_url": "https://github.com/jimjamscott22/contextgrid",
        "name": "contextgrid",
        "description": "Local-first project tracker",
        "primary_language": "Python",
        "stack": "FastAPI + React + Tailwind",
        "stack_source": "manifests",
        "package_manager": "uv + npm",
    }
    paths = [r.url.path for r in seen]
    assert BASE + "/languages" not in paths  # stack came from manifests
    assert len(seen) <= 6
    tree_req = next(r for r in seen if r.url.path.endswith("/git/trees/main"))
    assert tree_req.url.params.get("recursive") == "1"
    manifest_req = next(r for r in seen if r.url.path.endswith("pyproject.toml"))
    assert manifest_req.headers["accept"] == "application/vnd.github.raw"
    assert manifest_req.url.params.get("ref") == "main"


def test_fetch_sends_required_headers_and_no_token_when_unset():
    seen: List[httpx.Request] = []
    fetch_repo_preview("jimjamscott22", "contextgrid", None, client=_make_client(seen=seen))
    first = seen[0]
    assert first.headers["accept"] == "application/vnd.github+json"
    assert first.headers["x-github-api-version"] == "2022-11-28"
    assert first.headers["user-agent"] == "contextgrid"
    assert all("authorization" not in r.headers for r in seen)


def test_fetch_sends_token_when_set():
    seen: List[httpx.Request] = []
    result = fetch_repo_preview("jimjamscott22", "contextgrid", "ghp_secret", client=_make_client(seen=seen))
    assert all(r.headers["authorization"] == "Bearer ghp_secret" for r in seen)
    assert "ghp_secret" not in json.dumps(result)


def test_fetch_repo_404_mentions_token():
    client = _make_client({BASE: lambda r: httpx.Response(404, json={"message": "Not Found"})})
    with pytest.raises(GitHubError) as exc:
        fetch_repo_preview("jimjamscott22", "contextgrid", None, client=client)
    assert exc.value.status_code == 404
    assert "GITHUB_TOKEN" in exc.value.detail


def test_fetch_repo_401_becomes_502_without_leaking_token():
    client = _make_client({BASE: lambda r: httpx.Response(401, json={"message": "Bad credentials"})})
    with pytest.raises(GitHubError) as exc:
        fetch_repo_preview("jimjamscott22", "contextgrid", "ghp_secret", client=client)
    assert exc.value.status_code == 502
    assert "GITHUB_TOKEN" in exc.value.detail
    assert "ghp_secret" not in exc.value.detail


@pytest.mark.parametrize("status", [403, 429])
def test_fetch_rate_limited_becomes_429(status):
    client = _make_client({
        BASE: lambda r: httpx.Response(status, headers={"X-RateLimit-Remaining": "0"}, json={}),
    })
    with pytest.raises(GitHubError) as exc:
        fetch_repo_preview("jimjamscott22", "contextgrid", None, client=client)
    assert exc.value.status_code == 429
    assert "GITHUB_TOKEN" in exc.value.detail


def test_fetch_403_with_retry_after_becomes_429():
    client = _make_client({
        BASE: lambda r: httpx.Response(
            403, headers={"Retry-After": "60", "X-RateLimit-Remaining": "4999"}, json={}
        ),
    })
    with pytest.raises(GitHubError) as exc:
        fetch_repo_preview("jimjamscott22", "contextgrid", None, client=client)
    assert exc.value.status_code == 429
    assert "rate limit" in exc.value.detail


def test_fetch_other_403_is_502():
    client = _make_client({BASE: lambda r: httpx.Response(403, json={"message": "Forbidden"})})
    with pytest.raises(GitHubError) as exc:
        fetch_repo_preview("jimjamscott22", "contextgrid", None, client=client)
    assert exc.value.status_code == 502


def test_fetch_github_5xx_is_502():
    client = _make_client({BASE: lambda r: httpx.Response(503)})
    with pytest.raises(GitHubError) as exc:
        fetch_repo_preview("jimjamscott22", "contextgrid", None, client=client)
    assert exc.value.status_code == 502


def test_fetch_timeout_is_502():
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out", request=request)

    with pytest.raises(GitHubError) as exc:
        fetch_repo_preview("jimjamscott22", "contextgrid", "ghp_secret", client=_make_client({BASE: boom}))
    assert exc.value.status_code == 502
    assert "ghp_secret" not in exc.value.detail


def test_fetch_tree_failure_still_returns_repo_fields():
    client = _make_client({BASE + "/git/trees/main": lambda r: httpx.Response(500)})
    result = fetch_repo_preview("jimjamscott22", "contextgrid", None, client=client)
    assert result["name"] == "contextgrid"
    assert result["description"] == "Local-first project tracker"
    assert result["primary_language"] == "Python"
    assert result["package_manager"] is None
    # No manifests readable → topics fallback.
    assert (result["stack"], result["stack_source"]) == ("FastAPI + React", "topics")


def test_fetch_manifest_404_falls_back_to_topics():
    client = _make_client({
        BASE + "/contents/pyproject.toml": lambda r: httpx.Response(404),
        BASE + "/contents/frontend/package.json": lambda r: httpx.Response(404),
    })
    result = fetch_repo_preview("jimjamscott22", "contextgrid", None, client=client)
    assert (result["stack"], result["stack_source"]) == ("FastAPI + React", "topics")
    assert result["package_manager"] == "uv + npm"


def test_fetch_language_fallback_and_languages_failure():
    no_topics = dict(REPO_JSON, topics=[])
    client = _make_client({
        BASE: lambda r: httpx.Response(200, json=no_topics),
        BASE + "/contents/pyproject.toml": lambda r: httpx.Response(404),
        BASE + "/contents/frontend/package.json": lambda r: httpx.Response(404),
    })
    result = fetch_repo_preview("jimjamscott22", "contextgrid", None, client=client)
    assert (result["stack"], result["stack_source"]) == ("Python + TypeScript", "languages")

    client = _make_client({
        BASE: lambda r: httpx.Response(200, json=no_topics),
        BASE + "/contents/pyproject.toml": lambda r: httpx.Response(404),
        BASE + "/contents/frontend/package.json": lambda r: httpx.Response(404),
        BASE + "/languages": lambda r: httpx.Response(500),
    })
    result = fetch_repo_preview("jimjamscott22", "contextgrid", None, client=client)
    assert (result["stack"], result["stack_source"]) == (None, None)


def test_fetch_truncated_tree_uses_returned_paths():
    truncated = {"truncated": True, "tree": [{"path": "uv.lock", "type": "blob"}]}
    client = _make_client({BASE + "/git/trees/main": lambda r: httpx.Response(200, json=truncated)})
    result = fetch_repo_preview("jimjamscott22", "contextgrid", None, client=client)
    assert result["package_manager"] == "uv"


def test_fetch_handles_null_repo_fields():
    sparse = {"name": "x", "description": None, "language": None, "topics": None,
              "default_branch": "main", "html_url": "https://github.com/jimjamscott22/contextgrid"}
    client = _make_client({BASE: lambda r: httpx.Response(200, json=sparse)})
    result = fetch_repo_preview("jimjamscott22", "contextgrid", None, client=client)
    assert result["description"] is None
    assert result["primary_language"] is None


def test_fetch_follows_rename_redirect_on_api_host_only():
    renamed = dict(REPO_JSON, full_name="jimjamscott22/contextgrid")
    seen: List[httpx.Request] = []
    client = _make_client({
        "/repos/jimjamscott22/oldname": lambda r: httpx.Response(
            301, headers={"Location": "https://api.github.com/repositories/42"}),
        "/repositories/42": lambda r: httpx.Response(200, json=renamed),
    }, seen=seen)
    result = fetch_repo_preview("jimjamscott22", "oldname", None, client=client)
    assert result["stack"] == "FastAPI + React + Tailwind"
    assert result["package_manager"] == "uv + npm"

    client = _make_client({
        "/repos/jimjamscott22/oldname": lambda r: httpx.Response(
            301, headers={"Location": "https://evil.example.com/repos/x/y"}),
    })
    with pytest.raises(GitHubError) as exc:
        fetch_repo_preview("jimjamscott22", "oldname", None, client=client)
    assert exc.value.status_code == 502


# =========================
# GET /api/github/preview
# =========================

from unittest.mock import patch  # noqa: E402

PREVIEW = {
    "owner": "jimjamscott22",
    "repo": "contextgrid",
    "repo_url": "https://github.com/jimjamscott22/contextgrid",
    "name": "contextgrid",
    "description": "Local-first project tracker",
    "primary_language": "Python",
    "stack": "FastAPI + React + Tailwind",
    "stack_source": "manifests",
    "package_manager": "uv + npm",
}


def test_endpoint_returns_preview(api_client):
    with patch("api.server.fetch_repo_preview", return_value=PREVIEW) as fetch, \
            patch("api.config.config.GITHUB_TOKEN", "ghp_secret"):
        resp = api_client.get(
            "/api/github/preview",
            params={"url": "git@github.com:jimjamscott22/contextgrid.git"},
        )
    assert resp.status_code == 200
    assert resp.json() == PREVIEW
    assert "ghp_secret" not in resp.text
    fetch.assert_called_once_with("jimjamscott22", "contextgrid", "ghp_secret")


@pytest.mark.parametrize("url", ["https://gitlab.com/a/b", "garbage", "https://github.com/a/.."])
def test_endpoint_rejects_non_github_url(api_client, url):
    with patch("api.server.fetch_repo_preview") as fetch:
        resp = api_client.get("/api/github/preview", params={"url": url})
    assert resp.status_code == 400
    fetch.assert_not_called()


def test_endpoint_maps_github_error(api_client):
    with patch("api.server.fetch_repo_preview", side_effect=GitHubError(429, "rate limit, set GITHUB_TOKEN")):
        resp = api_client.get("/api/github/preview", params={"url": "https://github.com/a/b"})
    assert resp.status_code == 429
    assert resp.json()["detail"] == "rate limit, set GITHUB_TOKEN"


def test_endpoint_requires_url(api_client):
    assert api_client.get("/api/github/preview").status_code == 422
    assert api_client.get("/api/github/preview", params={"url": ""}).status_code == 422
    assert api_client.get("/api/github/preview", params={"url": "x" * 501}).status_code == 422
