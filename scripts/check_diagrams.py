"""Exercise the diagram UI in Chromium with synthetic APIs and no database."""

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import (
    Browser, ConsoleMessage, Locator, Page, Request, Route, expect, sync_playwright,
)

GRAPH_PATH = "/api/graph"
MERMAID_PATH = "/api/mermaid/overview"
STORAGE_KEY = "contextgrid_mindmap_layout_v1"
STATUSES = ("active", "idea", "paused", "archived")
RELATIONSHIPS = ("depends_on", "part_of", "related_to")
LONG_LABEL = (
    "Project 01 with a long label for the shared workspace, "
    "dependency planning, and the diagram readability regression check"
)
VIEWPORTS = ((390, 844), (1440, 1000))


class MockWorkspace:
    """Serve deterministic diagram fixtures and record injected conditions."""

    def __init__(self, count: int) -> None:
        self.count = count
        self.mermaid_type = "mindmap"
        self.nodes = [
            {
                "id": index,
                "label": LONG_LABEL if index == 1 else f"Project {index:02}",
                "status": STATUSES[(index - 1) % len(STATUSES)] if count < 100 else "active",
                "project_type": None,
                "primary_language": None,
            }
            for index in range(1, count + 1)
        ]
        self.edges = [
            {
                "source": index,
                "target": index + 1,
                "relationship_type": RELATIONSHIPS[(index - 1) % len(RELATIONSHIPS)],
                "is_inferred": index % len(RELATIONSHIPS) == 0,
            }
            for index in range(1, count)
        ]
        if count > 4:
            self.edges.append({
                "source": 4, "target": 1, "relationship_type": "related_to",
                "is_inferred": False,
            })
            self.edges.append({
                "source": 2, "target": 5, "relationship_type": "same_language",
                "is_inferred": True,
            })
        self.failed_path: Optional[str] = None
        self.hanging_path: Optional[str] = None
        self.calls: Counter = Counter()
        self.expected_http_errors: Counter = Counter()
        self.unexpected_requests: List[str] = []

    def project(self, index: int) -> Dict:
        """Return the sidebar and project details representation of a fixture."""
        node = self.nodes[index - 1]
        return {
            **node,
            "name": node["label"],
            "description": "Synthetic project for browser verification.",
            "progress": 0,
            "created_at": "2026-11-16T12:00:00Z",
            "is_archived": int(node["status"] == "archived"),
        }

    def mermaid(self) -> str:
        """Return a native-size SVG fixture with enough width to need scrolling."""
        if self.mermaid_type == "mindmap":
            lines = ["mindmap", "  root((ContextGrid))"]
            for status in STATUSES:
                projects = [node for node in self.nodes if node["status"] == status]
                if projects:
                    lines.append(f"    {status.title()}")
                    lines.extend(f'      {node["label"][:35]}' for node in projects[:15])
            return "\n".join(lines)
        lines = ["flowchart LR"]
        lines.extend(f'P{node["id"]}["{node["label"]}"]' for node in self.nodes)
        lines.extend(f"P{i} --> P{i+1}" for i in range(1, self.count))
        return "\n".join(lines)

    def respond(self, route: Route) -> None:
        """Fulfill every API call locally, including deliberate failure cases."""
        parsed = urlsplit(route.request.url)
        path = parsed.path
        self.calls[path] += 1
        if route.request.method != "GET":
            self.unexpected_requests.append(f"{route.request.method} {path}")
            route.fulfill(status=405, json={"detail": "Unexpected mutation"})
        elif path == self.hanging_path:
            # Leaving the intercepted route unresolved simulates an indefinitely
            # pending request while the other view is exercised.
            return
        elif path == self.failed_path:
            self.expected_http_errors[path] += 1
            route.fulfill(status=503, json={"detail": f"Injected unavailable endpoint {path}"})
        elif path == GRAPH_PATH:
            route.fulfill(json={"nodes": self.nodes, "edges": self.edges})
        elif path == MERMAID_PATH:
            route.fulfill(json={"diagram_type": self.mermaid_type, "diagram": self.mermaid()})
        elif path == "/api/projects":
            query = parse_qs(parsed.query)
            offset = int(query.get("offset", ["0"])[0])
            limit = int(query.get("limit", ["50"])[0])
            projects = [self.project(i + 1) for i in range(offset, min(offset + limit, self.count))]
            route.fulfill(json={"projects": projects, "total": self.count})
        elif match := re.fullmatch(r"/api/projects/(\d+)", path):
            route.fulfill(json=self.project(int(match[1])))
        elif re.fullmatch(r"/api/projects/\d+/tags", path):
            route.fulfill(json=[])
        elif match := re.fullmatch(r"/api/projects/(\d+)/readme", path):
            route.fulfill(json={
                "project_id": int(match[1]), "content": "# Synthetic project",
                "source_ref": None, "fetched_at": "2026-11-16T12:00:00Z",
            })
        else:
            self.unexpected_requests.append(path)
            route.fulfill(status=501, json={"detail": "Missing test fixture"})


class BrowserCase:
    """Keep a fresh browser context and collect evidence for one scenario."""

    def __init__(
        self, browser: Browser, base_url: str, output: Path, name: str,
        viewport: Tuple[int, int], count: int,
    ) -> None:
        self.base_url = base_url
        self.output = output
        self.name = name
        self.workspace = MockWorkspace(count)
        self.context = browser.new_context(
            viewport={"width": viewport[0], "height": viewport[1]},
            color_scheme="light",
            service_workers="block",
        )
        self.page = self.context.new_page()
        self.page.set_default_timeout(8000)
        self.errors: List[str] = []
        self.warnings: List[str] = []
        self.page.on("pageerror", lambda error: self.errors.append(f"Page error: {error}"))
        self.page.on("console", self.record_console)
        self.page.on("requestfailed", self.record_request_failure)
        self.page.route(lambda url: urlsplit(url).path.startswith("/api/"), self.workspace.respond)

    def __enter__(self) -> "BrowserCase":
        return self

    def __exit__(self, exc_type: object, error: Optional[BaseException], traceback: object) -> None:
        try:
            if error is not None:
                diagnostics = {
                    "url": self.page.url,
                    "scenario": self.name,
                    "error": str(error),
                    "errors": self.errors,
                    "warnings": self.warnings,
                    "api_calls": dict(self.workspace.calls),
                    "unexpected_requests": self.workspace.unexpected_requests,
                }
                (self.output / f"{self.name}-failure.json").write_text(
                    json.dumps(diagnostics, indent=2), encoding="utf-8",
                )
                self.page.screenshot(path=self.output / f"{self.name}-failure.png", timeout=5000)
        finally:
            self.context.close()

    def record_console(self, message: ConsoleMessage) -> None:
        """Allow Chromium's 503 resource log only for requests we injected."""
        if message.type not in ("error", "warning"):
            return
        path = urlsplit(message.location.get("url", "")).path
        if (
            message.type == "error"
            and self.workspace.expected_http_errors[path] > 0
            and re.fullmatch(r"Failed to load resource: .*\b503\b.*", message.text)
        ):
            self.workspace.expected_http_errors[path] -= 1
            return
        entries = self.errors if message.type == "error" else self.warnings
        entries.append(message.text)

    def record_request_failure(self, request: Request) -> None:
        """Record unexpected failed requests without dumping request headers."""
        path = urlsplit(request.url).path
        if path != self.workspace.hanging_path:
            self.errors.append(f"Request failed: {path} ({request.failure})")

    def go(self, path: str, heading: str) -> None:
        """Verify that a route loaded the intended application view."""
        self.page.goto(f"{self.base_url}{path}")
        expect(self.page).to_have_title(re.compile("ContextGrid"))
        assert urlsplit(self.page.url).path == path
        expect(self.page.get_by_role("heading", level=1, name=heading, exact=True)).to_be_visible()

    def capture(self, suffix: str) -> None:
        """Save a screenshot outside the working tree."""
        self.page.screenshot(path=self.output / f"{self.name}-{suffix}.png", animations="disabled")

    def check_health(self) -> None:
        """Fail on framework overlays, page exceptions, or unmocked requests."""
        expect(self.page.locator("vite-error-overlay")).to_have_count(0)
        assert not self.workspace.unexpected_requests, self.workspace.unexpected_requests
        assert not self.errors, self.errors
        assert not self.warnings, self.warnings


def button(scope: Page | Locator, name: str) -> Locator:
    """Locate a button by its exact accessible name."""
    return scope.get_by_role("button", name=name, exact=True)


def diagram_tab(page: Page, name: str) -> None:
    """Switch views and check the selected state."""
    tab = button(page, name)
    tab.click()
    expect(tab).to_have_attribute("aria-pressed", "true")


def assert_contained(canvas: Locator, count: int) -> None:
    """Check all measured node bounds against the actual canvas rectangle."""
    expect(canvas.locator(".react-flow__node")).to_have_count(count)
    canvas.page.wait_for_function(
        """({ label, count }) => {
          const canvas = document.querySelector(`[aria-label="${label}"]`);
          const nodes = [...canvas.querySelectorAll('.react-flow__node')];
          const view = canvas.getBoundingClientRect();
          const tolerance = 1.5;
          return nodes.length === count && nodes.every(node => {
            const box = node.getBoundingClientRect();
            return box.width > 0 && box.height > 0 && box.left >= view.left - tolerance &&
              box.right <= view.right + tolerance && box.top >= view.top - tolerance &&
              box.bottom <= view.bottom + tolerance;
          });
        }""",
        arg={"label": canvas.get_attribute("aria-label"), "count": count},
    )


def assert_readable(canvas: Locator, node_id: str) -> None:
    """Check native-scale text and that the selected node is centered."""
    metrics = canvas.locator(f'.react-flow__node[data-id="{node_id}"] .diagram-node-label').evaluate(
        """label => {
          const node = label.closest('.react-flow__node');
          const viewport = node.closest('.react-flow__viewport');
          const bounds = node.getBoundingClientRect();
          const canvas = node.closest('.diagram-canvas').getBoundingClientRect();
          const zoom = new DOMMatrixReadOnly(getComputedStyle(viewport).transform).a;
          return {
            font: parseFloat(getComputedStyle(label).fontSize) * zoom,
            dx: Math.abs(bounds.left + bounds.width / 2 - canvas.left - canvas.width / 2),
            dy: Math.abs(bounds.top + bounds.height / 2 - canvas.top - canvas.height / 2),
          };
        }"""
    )
    assert metrics["font"] >= 14 and metrics["dx"] < 3 and metrics["dy"] < 3, metrics


def check_fullscreen(frame: Locator) -> bool:
    """Enter and exit fullscreen when Chromium reports native support."""
    supported = frame.evaluate("(element) => document.fullscreenEnabled && typeof element.requestFullscreen === 'function'")
    if not supported:
        expect(button(frame, "Expand")).to_have_count(0)
        print("  Fullscreen unavailable for this viewport.")
        return False
    button(frame, "Expand").click()
    expect(button(frame, "Exit fullscreen")).to_be_visible()
    assert frame.evaluate("(element) => document.fullscreenElement === element")
    return True


def close_fullscreen(frame: Locator) -> None:
    """Check the normal exit path and that the frame remains visible."""
    button(frame, "Exit fullscreen").click()
    expect(button(frame, "Expand")).to_be_visible()
    assert frame.evaluate("() => document.fullscreenElement === null")


def page_has_no_horizontal_overflow(page: Page) -> bool:
    """Measure document width independently of locally scrolling regions."""
    return page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1")


def check_graph(case: BrowserCase) -> None:
    """Verify both graph layouts, selection, filtering, and navigation."""
    page = case.page
    for path, heading, canvas_label, frame_name in (
        ("/graph", "Graph", "Project graph canvas", "Project relationships"),
        ("/diagrams", "Diagrams & Workspace Mindmap", "Mindmap canvas", "Workspace mindmap"),
    ):
        case.go(path, heading)
        frame = page.get_by_role("region", name=frame_name, exact=True)
        canvas = frame.get_by_role("region", name=canvas_label)
        count = case.workspace.count
        assert_contained(canvas, count)
        button(frame, "Fit").click()
        assert_contained(canvas, count)
        assert page_has_no_horizontal_overflow(page)
        case.capture(f"{path[1:]}-fit")

        project_list = frame.get_by_role("region", name="Project list")
        button(project_list, LONG_LABEL).click()
        details = project_list.get_by_role("region", name="Selected node details")
        expect(details.get_by_text(LONG_LABEL, exact=True)).to_be_visible()
        assert details.get_by_text(LONG_LABEL, exact=True).evaluate(
            "(label) => parseFloat(getComputedStyle(label).fontSize) >= 14"
        )
        button(frame, "Readable view").click()
        expect(frame.get_by_label("Canvas zoom")).to_have_text("100%")
        assert_readable(canvas, "1")
        case.capture(f"{path[1:]}-readable")

        project_list.get_by_role("searchbox", name="Search projects").fill("pROJECT 02")
        assert_contained(canvas, 1)
        project_list.get_by_label("Project status").select_option("active")
        expect(project_list.get_by_text("No matching nodes.")).to_be_visible()
        expect(canvas.locator(".react-flow__node")).to_have_count(0)
        button(project_list, "Clear filters").click()
        assert_contained(canvas, count)

        if path == "/graph":
            button(project_list, "Project 02").click()
            expect(project_list.get_by_role("link", name="Open project")).to_have_attribute("href", "/projects/2")
            button(frame, "Readable view").click()
            expect(frame.get_by_label("Canvas zoom")).to_have_text("100%")
            assert_readable(canvas, "2")
            canvas.locator('.react-flow__node[data-id="2"]').click()
            expect(page).to_have_url(re.compile(r"/projects/2$"))
            expect(page.get_by_role("heading", name="Project 02", level=1)).to_be_visible()
    case.check_health()


def check_studio(case: BrowserCase) -> None:
    """Exercise live editing, theme changes, view switches, and persistence."""
    page = case.page
    case.go("/diagrams", "Diagrams & Workspace Mindmap")
    assert case.workspace.calls[MERMAID_PATH] == 0
    frame = page.get_by_role("region", name="Workspace mindmap")
    canvas = frame.get_by_role("region", name="Mindmap canvas")
    project_list = frame.get_by_role("region", name="Project list")
    properties = frame.get_by_role("region", name="Node Properties")
    label = properties.get_by_label("Label Text")
    assert_contained(canvas, 6)
    expect(frame.get_by_text("Inferred relationship", exact=True)).to_be_visible()

    def check_edges() -> None:
        for name in ("Depends on", "Part of", "Related to", "Same language"):
            expect(canvas.locator(".react-flow__edge-text").filter(has_text=re.compile(f"^{name}$")).first).to_be_visible()
        explicit = canvas.locator('.react-flow__edge[data-testid="rf__edge-e-0-1-2"] path.react-flow__edge-path')
        inferred = canvas.locator('.react-flow__edge[data-testid="rf__edge-e-2-3-4"] path.react-flow__edge-path')
        assert explicit.evaluate("(path) => getComputedStyle(path).strokeDasharray === 'none'")
        assert inferred.evaluate("(path) => getComputedStyle(path).strokeDasharray !== 'none'")
        assert explicit.get_attribute("marker-end").startswith("url(")
        text = canvas.locator(".react-flow__edge-text").first
        background = canvas.locator(".react-flow__edge-textbg").first
        assert text.evaluate("(text, bg) => getComputedStyle(text).fill !== getComputedStyle(bg).fill", background.element_handle())

    check_edges()
    # Create a connection through actual React Flow handles while both nodes
    # are in view, then leave its type unset.
    project_5 = canvas.locator('.react-flow__node[data-id="5"]')
    project_1 = canvas.locator('.react-flow__node[data-id="1"]')
    project_5.locator('[data-handleid="bottom"]').click()
    project_1.locator('[data-handleid="top"]').click()
    expect(canvas.locator(".react-flow__edge")).to_have_count(len(case.workspace.edges) + 1)

    button(project_list, LONG_LABEL).click()
    label.fill("Edited planning project")
    canvas.locator(".react-flow__pane").click(position={"x": 12, "y": 12})
    expect(properties).to_have_count(0)
    button(project_list, "Edited planning project").click()
    expect(label).to_have_value("Edited planning project")

    button(frame, "Add Node").click()
    expect(label).to_have_value("New Node")
    label.fill("Studio custom note")
    button(properties, "Rose (Notice)").click()
    original_control = label.element_handle()
    if check_fullscreen(frame):
        assert label.element_handle() is not None
        assert label.evaluate("(current, original) => current === original", original_control)
        expect(label).to_have_value("Studio custom note")
        close_fullscreen(frame)

    diagram_tab(page, "Static Mermaid")
    expect(page.get_by_role("region", name="Mermaid diagram viewport").locator("svg")).to_be_visible()
    diagram_tab(page, "Interactive Studio")
    expect(label).to_have_value("Studio custom note")
    page.get_by_label("Theme", exact=True).select_option("dark-plus")
    expect(page.locator("html")).to_have_attribute("data-theme-mode", "dark")
    expect(label).to_have_value("Studio custom note")
    check_edges()
    case.capture("dark-studio")

    project_list.get_by_label("Project status").select_option("active")
    expect(button(project_list, "Studio custom note")).to_have_count(0)
    button(project_list, "Clear filters").click()
    expect(button(project_list, "Studio custom note")).to_be_visible()

    button(project_list, "Project 02").click()
    button(properties, "Delete Node").click()
    expect(button(project_list, "Project 02")).to_have_count(0)
    expect(canvas.locator(".react-flow__node")).to_have_count(6)
    button(frame, "Save Layout").click()
    expect(frame.get_by_text("Saved!", exact=True)).to_be_visible()
    snapshot = page.evaluate("(key) => JSON.parse(localStorage.getItem(key))", STORAGE_KEY)
    custom = next(node for node in snapshot["nodes"] if node["data"]["label"] == "Studio custom note")
    assert custom["data"]["bgColor"] == "#FFE4E6"
    assert not any(key.startswith("on") for key in custom["data"])
    assert all("2" not in (edge["source"], edge["target"]) for edge in snapshot["edges"])
    connection = next(edge for edge in snapshot["edges"] if (edge["source"], edge["target"]) == ("5", "1"))
    assert "label" not in connection

    page.reload()
    expect(button(project_list, "Edited planning project")).to_be_visible()
    expect(button(project_list, "Studio custom note")).to_be_visible()
    expect(button(project_list, "Project 02")).to_have_count(0)
    restored = canvas.locator(f'.react-flow__node[data-id="{custom["id"]}"]')
    expect(restored.locator(".diagram-node-label")).to_have_text("Studio custom note")
    expect(canvas.locator(f'.react-flow__edge[data-testid="rf__edge-{connection["id"]}"]')).to_have_count(1)
    position = restored.evaluate("(element) => [new DOMMatrix(element.style.transform).e, new DOMMatrix(element.style.transform).f]")
    assert abs(position[0] - custom["position"]["x"]) <= 1, position
    assert abs(position[1] - custom["position"]["y"]) <= 1, position
    button(frame, "Reset Layout").click()
    expect(button(project_list, LONG_LABEL)).to_be_visible()
    expect(button(project_list, "Project 02")).to_be_visible()
    expect(button(project_list, "Studio custom note")).to_have_count(0)
    assert page.evaluate("(key) => localStorage.getItem(key)", STORAGE_KEY) is None
    assert_contained(canvas, 6)
    case.check_health()


def check_mermaid(case: BrowserCase) -> None:
    """Measure rendered SVG dimensions, scrolling, theming, and fullscreen."""
    page = case.page
    # Use a wide flowchart here to stress scrolling in both viewport sizes.
    # The studio and isolation scenarios also render the API's mindmap shape.
    case.workspace.mermaid_type = "flowchart"
    case.go("/diagrams", "Diagrams & Workspace Mindmap")
    diagram_tab(page, "Static Mermaid")
    frame = page.get_by_role("region", name="Workspace overview (flowchart)", exact=True)
    viewport = frame.get_by_role("region", name="Mermaid diagram viewport")
    svg = viewport.locator("svg")
    expect(svg).to_be_visible()
    expect(frame.get_by_label("Mermaid zoom")).to_have_text("100%")
    native = svg.evaluate("(svg) => [svg.viewBox.baseVal.width, svg.viewBox.baseVal.height]")
    assert svg.bounding_box() is not None
    assert abs(svg.bounding_box()["width"] - native[0]) < 1
    assert abs(svg.bounding_box()["height"] - native[1]) < 1
    overflow = viewport.evaluate("(box) => ({ width: box.clientWidth, content: box.scrollWidth })")
    assert overflow["content"] > overflow["width"], overflow
    assert page_has_no_horizontal_overflow(page)
    assert viewport.evaluate("(box) => { box.scrollLeft = 200; return box.scrollLeft; }") > 0
    label = svg.locator(".nodeLabel").first
    assert label.evaluate("(element) => parseFloat(getComputedStyle(element).fontSize) >= 14")
    case.capture("mermaid-actual")

    button(frame, "Zoom out").click()
    expect(frame.get_by_label("Mermaid zoom")).to_have_text("75%")
    assert abs(svg.bounding_box()["width"] - native[0] * 0.75) < 1
    button(frame, "Zoom in").click()
    expect(frame.get_by_label("Mermaid zoom")).to_have_text("100%")
    button(frame, "Fit diagram").click()
    expect(frame.get_by_text(re.compile("read small labels"))).to_be_visible()
    assert viewport.evaluate(
        "(box) => box.scrollWidth <= box.clientWidth + 1 && box.scrollHeight <= box.clientHeight + 1"
    )
    case.capture("mermaid-fit")
    button(frame, "Actual size").click()
    expect(frame.get_by_label("Mermaid zoom")).to_have_text("100%")
    assert abs(svg.bounding_box()["width"] - native[0]) < 1

    frame.get_by_text("Show source", exact=True).click()
    expect(frame.locator("details pre")).to_have_text(case.workspace.mermaid())
    assert viewport.locator("pre").count() == 0
    button(frame, "Zoom in").click()
    old_id = svg.get_attribute("id")
    page.get_by_label("Theme", exact=True).select_option("dark-plus")
    expect(page.locator("html")).to_have_attribute("data-theme-mode", "dark")
    expect(svg).not_to_have_attribute("id", old_id)
    expect(svg).to_be_visible()
    expect(frame.get_by_label("Mermaid zoom")).to_have_text("125%")
    expect(frame.locator("details")).to_have_attribute("open", "")
    if check_fullscreen(frame):
        expect(svg).to_be_visible()
        expect(frame.get_by_label("Mermaid zoom")).to_have_text("125%")
        close_fullscreen(frame)
    assert page_has_no_horizontal_overflow(page)
    case.check_health()


def check_sizes(case: BrowserCase) -> None:
    """Exercise the size extremes without relying on a particular zoom value."""
    case.go("/graph", "Graph")
    if case.workspace.count == 0:
        expect(case.page.get_by_text("No projects to graph yet")).to_be_visible()
        case.go("/diagrams", "Diagrams & Workspace Mindmap")
        expect(case.page.get_by_text("Starter mindmap for an empty workspace.", exact=False)).to_be_visible()
        diagram_tab(case.page, "Static Mermaid")
        expect(case.page.get_by_text("No Mermaid diagram yet")).to_be_visible()
    else:
        canvas = case.page.get_by_role("region", name="Project graph canvas")
        button(case.page, "Fit").click()
        assert_contained(canvas, case.workspace.count)
        button(case.page, "Readable view").click()
        expect(case.page.get_by_label("Canvas zoom")).to_have_text("100%")
        assert_readable(canvas, "1")
    case.check_health()


def check_isolation(case: BrowserCase, affected: str, *, hangs: bool) -> None:
    """Exercise either inactive/failing endpoint and retry only that endpoint."""
    page = case.page
    workspace = case.workspace
    if hangs:
        workspace.hanging_path = affected
    else:
        workspace.failed_path = affected
    case.go("/diagrams", "Diagrams & Workspace Mindmap")
    affected_view = "Interactive Studio" if affected == GRAPH_PATH else "Static Mermaid"
    healthy_view = "Static Mermaid" if affected_view == "Interactive Studio" else "Interactive Studio"
    error_text = f"Injected unavailable endpoint {affected}"

    def assert_healthy() -> None:
        if healthy_view == "Interactive Studio":
            expect(button(page, "Add Node")).to_be_visible()
        else:
            expect(page.get_by_role("region", name="Mermaid diagram viewport").locator("svg")).to_be_visible()

    diagram_tab(page, affected_view)
    if hangs:
        loading_text = "Loading studio…" if affected == GRAPH_PATH else "Loading Mermaid…"
        expect(page.get_by_text(loading_text)).to_be_visible()
    diagram_tab(page, healthy_view)
    assert_healthy()
    diagram_tab(page, affected_view)
    if hangs:
        expect(page.get_by_text(loading_text)).to_be_visible()
        assert workspace.calls[affected] == 1
    else:
        expect(page.get_by_text(error_text)).to_be_visible(timeout=15000)
        healthy_path = GRAPH_PATH if affected == MERMAID_PATH else MERMAID_PATH
        original_calls = workspace.calls[healthy_path]
        workspace.failed_path = None
        button(page, "Retry").click()
        expect(page.get_by_text(error_text)).to_have_count(0)
        if affected == GRAPH_PATH:
            expect(button(page, "Add Node")).to_be_visible()
        else:
            expect(page.get_by_role("region", name="Mermaid diagram viewport").locator("svg")).to_be_visible()
        assert workspace.calls[healthy_path] == original_calls
    diagram_tab(page, healthy_view)
    assert_healthy()
    case.check_health()


def main() -> int:
    """Run the diagram regression checks and return a failing process status on errors."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:5173")
    parser.add_argument("--output-dir", type=Path, default=Path("/tmp/contextgrid-diagram-qa"))
    parser.add_argument("--chromium-path", type=Path)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if output.is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error("--output-dir must be outside the repository")
    output.mkdir(parents=True, exist_ok=True)
    base_url = args.base_url.rstrip("/")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium_path)
        print(f"Chromium {browser.version}", flush=True)
        try:
            for viewport in VIEWPORTS:
                for name, check, count in (
                    ("graph", check_graph, 24),
                    ("studio", check_studio, 6),
                    ("mermaid", check_mermaid, 24),
                ):
                    size = f"{viewport[0]}x{viewport[1]}"
                    with BrowserCase(browser, base_url, output, f"{size}-{name}", viewport, count) as case:
                        check(case)
                    print(f"Passed {size} {name}", flush=True)
            for count in (0, 1, 100):
                with BrowserCase(browser, base_url, output, f"size-{count}", VIEWPORTS[0], count) as case:
                    check_sizes(case)
                print(f"Passed {count}-project fixture", flush=True)
            for affected in (GRAPH_PATH, MERMAID_PATH):
                for hangs in (False, True):
                    name = f"{affected.rsplit('/', 1)[-1]}-{'hanging' if hangs else '503'}"
                    with BrowserCase(browser, base_url, output, name, VIEWPORTS[0], 6) as case:
                        check_isolation(case, affected, hangs=hangs)
                    print(f"Passed {name} isolation", flush=True)
        finally:
            browser.close()
    print(f"Screenshots: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
