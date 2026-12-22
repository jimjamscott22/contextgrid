"""Contract tests for the owned GitHub repository browser."""

import httpx
import pytest

TOKEN = "sentinel-github-token"
ROUTE = "/api/github/repositories"
NEXT_URL = "https://api.github.com/user/repos?affiliation=owner&per_page=100&page=2"


def repo(repo_id, name, private=False, **extra):
    return {
        "id": repo_id, "name": name,
        "html_url": f"https://github.com/example/{name}",
        "private": private, **extra,
    }


def page(rows, next_url=None):
    headers = {"Link": f'<{next_url}>; rel="next"'} if next_url else {}
    return httpx.Response(200, json=rows, headers=headers)


@pytest.fixture
def upstream(monkeypatch):
    """Inject a transport into the real listing function and record requests."""
    original = httpx.AsyncClient
    seen = []
    responses = []

    def handler(request):
        seen.append(request)
        assert str(request.url).startswith("https://api.github.com/user/repos?")
        assert request.url.params["affiliation"] == "owner"
        assert request.url.params["per_page"] == "100"
        assert request.headers["authorization"] == f"Bearer {TOKEN}"
        response = responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    def make_client(**kwargs):
        return original(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr("api.github.httpx.AsyncClient", make_client)
    monkeypatch.setattr("api.config.config.GITHUB_TOKEN", TOKEN)
    monkeypatch.setattr("api.config.config.API_TOKEN", None)
    return responses, seen


@pytest.mark.asyncio
async def test_listing_sorts_all_pages_and_deduplicates(upstream):
    from api.github import fetch_owned_repositories

    responses, seen = upstream
    first = [repo(i, f"repo-{i:03}") for i in range(3, 101)]
    first += [repo(2, "beta", private=True, archived=True), repo(101, "Beta", fork=True)]
    responses.extend([page(first, NEXT_URL), page([repo(1, "Alpha"), first[0]])])
    result = await fetch_owned_repositories(TOKEN)
    assert len(result) == 101
    assert [row.name for row in result[:3]] == ["Alpha", "beta", "Beta"]
    assert result[1].private is True
    assert result[2].private is False
    assert len(seen) == 2
    assert seen[1].url.params["page"] == "2"
    assert not responses


def test_empty_list(api_client, upstream):
    responses, seen = upstream
    responses.append(page([]))
    result = api_client.get(ROUTE)
    assert result.status_code == 200
    assert result.json() == {"repositories": []}
    assert result.headers["cache-control"] == "no-store"
    assert len(seen) == 1


def test_route_shape_and_private_entries(api_client, upstream):
    responses, seen = upstream
    responses.append(page([repo(2, "beta", private=True, fork=True), repo(1, "Alpha")]))
    result = api_client.get(ROUTE)
    assert result.status_code == 200
    assert result.json() == {"repositories": [repo(1, "Alpha"), repo(2, "beta", private=True)]}
    assert result.headers["cache-control"] == "no-store"
    assert len(seen) == 1
    assert TOKEN not in result.text


@pytest.mark.parametrize("url", [
    "https://evil.example/user/repos?page=2",
    "https://api.github.com/repos?page=2",
    "http://api.github.com/user/repos?page=2",
    "https://api.github.com/user/repos?page=1",
    "https://api.github.com/user/repos?page=2&page=3",
    "https://api.github.com/user/repos?page=oops",
    "https://api.github.com/user/repos?page=2&affiliation=collaborator",
    "https://api.github.com/user/repos?page=2&per_page=1",
    "https://api.github.com/user/repos?page=2#fragment",
    "https://user@api.github.com/user/repos?page=2",
])
def test_unexpected_next_link_is_rejected(api_client, upstream, url):
    responses, seen = upstream
    responses.append(page([repo(1, "Alpha")], url))
    result = api_client.get(ROUTE)
    assert result.status_code == 502
    assert result.headers["cache-control"] == "no-store"
    assert len(seen) == 1
    assert TOKEN not in result.text


def test_repeated_page_rejected(api_client, upstream):
    responses, seen = upstream
    responses.extend([page([], NEXT_URL), page([], NEXT_URL)])
    assert api_client.get(ROUTE).status_code == 502
    assert len(seen) == 2


@pytest.mark.parametrize("rows", [
    {}, [None], [repo(True, "Alpha")], [repo(1, "Alpha", private="false")],
    [repo(1, "Alpha", html_url="https://evil.example/example/Alpha")],
    [repo(1, "Alpha", html_url="https://github.com/example/Other")],
    [repo(1, "Alpha", html_url="https://github.com/example/Alpha?token=secret")],
    [{"id": 1, "name": "Alpha", "private": False}],
])
def test_invalid_page_fails_entire_request(api_client, upstream, rows):
    responses, seen = upstream
    responses.extend([page([repo(1, "Alpha")], NEXT_URL), page(rows)])
    result = api_client.get(ROUTE)
    assert result.status_code == 502
    assert "repositories" not in result.json()
    assert len(seen) == 2


@pytest.mark.parametrize("status,headers,expected", [
    (401, {}, 403), (403, {}, 403), (403, {"Retry-After": "60"}, 429),
    (403, {"X-RateLimit-Remaining": "0"}, 429), (429, {}, 429),
    (500, {}, 502), (404, {}, 502),
    (302, {"Location": "https://evil.example/"}, 502),
])
def test_upstream_status_and_redaction(api_client, upstream, caplog, status, headers, expected):
    responses, seen = upstream
    responses.extend([page([repo(1, "Alpha")], NEXT_URL), httpx.Response(status, text=TOKEN, headers=headers)])
    result = api_client.get(ROUTE)
    assert result.status_code == expected
    assert result.headers["cache-control"] == "no-store"
    assert TOKEN not in result.text
    assert TOKEN not in caplog.text
    assert len(seen) == 2
    if "Retry-After" in headers:
        assert "60" in result.json()["detail"]


@pytest.mark.parametrize("error,expected", [
    (httpx.ReadTimeout(TOKEN), 504), (httpx.ConnectError(TOKEN), 502),
])
def test_transport_errors(api_client, upstream, caplog, error, expected):
    responses, seen = upstream
    responses.append(error)
    result = api_client.get(ROUTE)
    assert result.status_code == expected
    assert TOKEN not in result.text
    assert TOKEN not in caplog.text
    assert len(seen) == 1


def test_missing_configuration_and_auth_make_no_upstream_calls(api_client, upstream, monkeypatch):
    _, seen = upstream
    monkeypatch.setattr("api.config.config.GITHUB_TOKEN", None)
    response = api_client.get(ROUTE)
    assert response.status_code == 503
    assert "GITHUB_TOKEN" in response.json()["detail"]
    assert response.headers["cache-control"] == "no-store"
    monkeypatch.setattr("api.config.config.API_TOKEN", "contextgrid-secret")
    monkeypatch.setattr("api.config.config.GITHUB_TOKEN", TOKEN)
    response = api_client.get(ROUTE)
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"
    assert seen == []


def test_authenticated_route_and_standard_link_header(api_client, upstream, monkeypatch):
    responses, seen = upstream
    monkeypatch.setattr("api.config.config.API_TOKEN", "contextgrid-secret")
    responses.extend([
        httpx.Response(200, json=[repo(2, "beta")], headers={
            "Link": f'<{NEXT_URL}>; rel="next", <{NEXT_URL}>; rel="last"',
        }),
        page([repo(1, "Alpha")]),
    ])
    response = api_client.get(ROUTE, headers={"Authorization": "Bearer contextgrid-secret"})
    assert response.status_code == 200
    assert [row["name"] for row in response.json()["repositories"]] == ["Alpha", "beta"]
    assert len(seen) == 2


def test_rate_limit_reset_time_is_reported(api_client, upstream):
    responses, _ = upstream
    responses.append(httpx.Response(403, headers={
        "X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1800000000",
    }))
    response = api_client.get(ROUTE)
    assert response.status_code == 429
    assert "2027-01-15 08:00:00 UTC" in response.json()["detail"]


@pytest.mark.parametrize("response", [
    httpx.Response(200, content=b"not JSON"),
    httpx.Response(200, json=[], headers={"Link": 'invalid; rel="next"'}),
    httpx.Response(200, json=[], headers={"Link": f'<{NEXT_URL}>; rel="next", <{NEXT_URL}>; rel="next"'}),
])
def test_malformed_json_or_link_fails(api_client, upstream, response):
    responses, seen = upstream
    responses.append(response)
    assert api_client.get(ROUTE).status_code == 502
    assert len(seen) == 1
