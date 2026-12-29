"""
ContextGrid Web UI
FastAPI application for browsing and managing projects
"""

from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, Form, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from html.parser import HTMLParser
from pathlib import Path
from typing import AsyncIterator, Optional, List, Dict, Tuple
import logging
import markdown as md_lib
import os
import sys
from urllib.parse import urlparse
import httpx
from dotenv import load_dotenv

# Add project root to path so "src" is importable when running this file directly
project_root = Path(__file__).resolve().parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))
from src.utils.paths import get_base_dir
from src.utils.request_guard import RequestGuardMiddleware, allowed_hosts_from_env
from src.project_types import (
    PROJECT_TYPE_LABELS,
    PROJECT_TYPE_VALUES,
    project_type_label,
)

BASE_DIR = get_base_dir()
ENV_FILE = BASE_DIR / ".env"

from src import async_models as models

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Close the shared async API client when the app shuts down."""
    yield
    await models.aclose_client()


# Initialize FastAPI app
app = FastAPI(
    title="ContextGrid",
    description="Personal project tracker - Local-first web interface",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(RequestGuardMiddleware, allowed_hosts=allowed_hosts_from_env())

logger = logging.getLogger(__name__)


def _redirect_to_project(project_id: int) -> RedirectResponse:
    """303-redirect to a project's detail page using a validated local path."""
    path = f"/projects/{int(project_id)}"
    parsed = urlparse(path)
    if parsed.scheme or parsed.netloc or not path.startswith("/") or path.startswith("//"):
        return RedirectResponse(url="/projects", status_code=303)
    return RedirectResponse(url=path, status_code=303)

# Setup static files and templates
STATIC_DIR = get_base_dir() / "web" / "static"
TEMPLATE_DIR = get_base_dir() / "web" / "templates"

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(TEMPLATE_DIR))
templates.env.globals["api_base_url"] = os.getenv("API_ENDPOINT", "http://localhost:8003").rstrip("/")
templates.env.globals["project_type_label"] = project_type_label
templates.env.globals["project_type_labels"] = PROJECT_TYPE_LABELS
templates.env.globals["project_type_options"] = tuple(
    (value, PROJECT_TYPE_LABELS[value]) for value in PROJECT_TYPE_VALUES
)

API_ENDPOINT = os.getenv("API_ENDPOINT", "http://localhost:8003").rstrip("/")


def _api_auth_headers() -> Dict[str, str]:
    """Authorization headers for server-side API calls when API_TOKEN is set."""
    token = os.getenv("API_TOKEN", "").strip()
    if not token:
        return {}
    return {"Authorization": f"Bearer {token}"}


def _public_upload_url(relative_url: str) -> str:
    """Build a browser-reachable upload URL, including token query when required."""
    absolute = f"{API_ENDPOINT}{relative_url}"
    token = os.getenv("API_TOKEN", "").strip()
    if not token:
        return absolute
    separator = "&" if "?" in absolute else "?"
    return f"{absolute}{separator}token={token}"

ALLOWED_MARKDOWN_TAGS = {
    "a", "abbr", "blockquote", "br", "code", "dd", "del", "details",
    "div", "dl", "dt", "em", "h1", "h2", "h3", "h4", "h5", "h6",
    "hr", "img", "ins", "kbd", "li", "ol", "p", "pre", "span",
    "strong", "summary", "table", "tbody", "td", "th", "thead",
    "tr", "ul",
}

ALLOWED_MARKDOWN_ATTRIBUTES = {
    "a": {"href", "title"},
    "abbr": {"title"},
    "img": {"alt", "src", "title"},
    "th": {"align"},
    "td": {"align"},
    "div": {"class"},
    "span": {"class"},
    "code": {"class"},
    "pre": {"class"},
}

ALLOWED_URL_SCHEMES = ("http://", "https://", "mailto:", "#", "/")


class MarkdownSanitizer(HTMLParser):
    """Restrict rendered Markdown HTML to safe tags and attributes."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self._skip_stack: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        """Handle an opening HTML tag from rendered Markdown."""
        if self._skip_stack:
            return

        tag = tag.lower()
        if tag in {"script", "style", "iframe", "object", "embed"}:
            self._skip_stack.append(tag)
            return

        if tag not in ALLOWED_MARKDOWN_TAGS:
            return

        safe_attrs = self._safe_attrs(tag, attrs)
        attr_text = "".join(
            f' {name}="{self._escape_attr(value)}"'
            for name, value in safe_attrs
        )
        self.parts.append(f"<{tag}{attr_text}>")

    def handle_endtag(self, tag: str) -> None:
        """Handle a closing HTML tag from rendered Markdown."""
        tag = tag.lower()
        if self._skip_stack:
            if self._skip_stack[-1] == tag:
                self._skip_stack.pop()
            return

        if tag in ALLOWED_MARKDOWN_TAGS:
            self.parts.append(f"</{tag}>")

    def handle_startendtag(
        self,
        tag: str,
        attrs: List[Tuple[str, Optional[str]]]
    ) -> None:
        """Handle a self-closing HTML tag from rendered Markdown."""
        self.handle_starttag(tag, attrs)

    def handle_data(self, data: str) -> None:
        """Escape text nodes in rendered Markdown."""
        if not self._skip_stack:
            self.parts.append(self._escape_text(data))

    def handle_entityref(self, name: str) -> None:
        """Preserve safe named character references."""
        if not self._skip_stack:
            self.parts.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        """Preserve safe numeric character references."""
        if not self._skip_stack:
            self.parts.append(f"&#{name};")

    def get_html(self) -> str:
        """Return sanitized HTML."""
        return "".join(self.parts)

    def _safe_attrs(
        self,
        tag: str,
        attrs: List[Tuple[str, Optional[str]]]
    ) -> List[Tuple[str, str]]:
        safe_attrs = []
        allowed = ALLOWED_MARKDOWN_ATTRIBUTES.get(tag, set())
        for name, value in attrs:
            name = name.lower()
            value = value or ""
            if name not in allowed:
                continue
            if name in {"href", "src"} and not value.startswith(ALLOWED_URL_SCHEMES):
                continue
            safe_attrs.append((name, value))
        if tag == "a":
            safe_attrs.append(("rel", "noopener noreferrer"))
        return safe_attrs

    @staticmethod
    def _escape_text(value: str) -> str:
        return (
            value.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )

    @classmethod
    def _escape_attr(cls, value: str) -> str:
        return cls._escape_text(value).replace('"', "&quot;")


def _sanitize_html(content: str) -> str:
    """Sanitize rendered Markdown HTML."""
    sanitizer = MarkdownSanitizer()
    sanitizer.feed(content)
    sanitizer.close()
    return sanitizer.get_html()


def _render_markdown(content: str) -> str:
    """Render a Markdown string to safe HTML."""
    if not content:
        return ""
    rendered = md_lib.markdown(
        content,
        extensions=["fenced_code", "tables", "toc"],
    )
    return _sanitize_html(rendered)


templates.env.filters["render_markdown"] = _render_markdown



async def get_project_screenshots(project_id: int) -> List[Dict[str, str]]:
    """Fetch screenshots for a project from the API server."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(
                f"{API_ENDPOINT}/api/projects/{project_id}/screenshots",
                headers=_api_auth_headers(),
            )
            response.raise_for_status()
            data = response.json()
            # Rewrite relative URLs to absolute API URLs so the browser can reach them
            screenshots = []
            for s in data.get("screenshots", []):
                s["url"] = _public_upload_url(s["url"])
                screenshots.append(s)
            return screenshots
    except Exception:
        return []


# =========================
# Routes
# =========================

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    """Home page with dashboard overview."""
    # Get project counts by status
    all_projects = await models.list_projects()
    
    status_counts = {
        "active": 0,
        "idea": 0,
        "paused": 0,
        "archived": 0
    }
    
    for project in all_projects:
        status = project.get("status", "idea")
        if status in status_counts:
            status_counts[status] += 1
    
    # Get recent projects (last worked on)
    recent_projects = all_projects[:5]  # Already sorted by last_worked_at

    # Add screenshots to each project
    for project in recent_projects:
        project['screenshots'] = await get_project_screenshots(project['id'])

    # Get activity heatmap data
    try:
        heatmap_data = await models.get_activity_heatmap(days=365)
    except Exception as e:
        print(f"Warning: Failed to fetch heatmap data: {e}")
        heatmap_data = {"days": [], "streak": {"current_streak": 0, "longest_streak": 0}}

    return templates.TemplateResponse(
        request,
        "home.html",
        {
            "request": request,
            "status_counts": status_counts,
            "total_projects": len(all_projects),
            "recent_projects": recent_projects,
            "heatmap_data": heatmap_data
        }
    )


@app.get("/projects", response_class=HTMLResponse)
async def projects_list(
    request: Request,
    status: str = None,
    tag: str = None,
    search: str = None,
    page: int = 1,
    sort: str = "last_worked_at",
    order: str = "desc"
):
    """List all projects with optional filtering, search, pagination, and sorting."""
    # Validate page number
    if page < 1:
        page = 1
    
    # Pagination settings
    per_page = 15
    offset = (page - 1) * per_page
    
    # Fetch projects based on filters
    if search and search.strip():
        # Search projects with pagination
        total_count = await models.get_projects_count(status, None, search)
        projects = await models.search_projects(
            search,
            status=status,
            limit=per_page,
            offset=offset,
            sort_by=sort,
            sort_order=order
        )
    elif tag:
        total_count = await models.get_projects_count(status, tag)
        projects = await models.list_projects_by_tag(
            tag,
            status=status,
            limit=per_page,
            offset=offset,
            sort_by=sort,
            sort_order=order
        )
    else:
        total_count = await models.get_projects_count(status, None)
        projects = await models.list_projects(
            status=status,
            limit=per_page,
            offset=offset,
            sort_by=sort,
            sort_order=order
        )
    
    # Calculate pagination info
    total_pages = (total_count + per_page - 1) // per_page  # Ceiling division
    has_prev = page > 1
    has_next = page < total_pages
    
    # Get all tags for filter UI
    all_tags = await models.list_all_tags()
    
    return templates.TemplateResponse(
        request,
        "projects.html",
        {
            "request": request,
            "projects": projects,
            "all_tags": all_tags,
            "current_status": status,
            "current_tag": tag,
            "search_query": search,
            "current_page": page,
            "total_pages": total_pages,
            "total_count": total_count,
            "has_prev": has_prev,
            "has_next": has_next,
            "sort": sort,
            "order": order
        }
    )


@app.get("/projects/new", response_class=HTMLResponse)
async def project_new_form(request: Request):
    """Show the new project creation form."""
    return templates.TemplateResponse(
        request,
        "project_form.html",
        {
            "request": request,
            "error": None,
            "form_data": {}
        }
    )


@app.post("/projects/new")
async def project_create(
    request: Request,
    name: str = Form(...),
    description: Optional[str] = Form(None),
    status: str = Form("idea"),
    project_type: Optional[str] = Form(None),
    primary_language: Optional[str] = Form(None),
    stack: Optional[str] = Form(None),
    repo_url: Optional[str] = Form(None),
    scope_size: Optional[str] = Form(None),
    learning_goal: Optional[str] = Form(None),
    progress: Optional[int] = Form(0),
    folder_structure: Optional[str] = Form(None),
    folder_structure_img_url: Optional[str] = Form(None),
    package_manager: Optional[str] = Form(None),
):
    """Handle project creation form submission."""
    # Validate required fields
    if not name or not name.strip():
        return templates.TemplateResponse(
            request,
            "project_form.html",
            {
                "request": request,
                "error": "Project name is required",
                "form_data": {
                    "name": name,
                    "description": description,
                    "status": status,
                    "project_type": project_type,
                    "primary_language": primary_language,
                    "stack": stack,
                    "repo_url": repo_url,
                    "scope_size": scope_size,
                    "learning_goal": learning_goal,
                    "progress": progress,
                    "folder_structure": folder_structure,
                    "folder_structure_img_url": folder_structure_img_url,
                    "package_manager": package_manager,
                }
            },
            status_code=400
        )

    # Validate URL format if provided
    if repo_url and repo_url.strip():
        repo_url = repo_url.strip()
        if not (repo_url.startswith("http://") or repo_url.startswith("https://") or repo_url.startswith("git@")):
            return templates.TemplateResponse(
                request,
                "project_form.html",
                {
                    "request": request,
                    "error": "Repository URL must start with http://, https://, or git@",
                    "form_data": {
                        "name": name,
                        "description": description,
                        "status": status,
                        "project_type": project_type,
                        "primary_language": primary_language,
                        "stack": stack,
                        "repo_url": repo_url,
                        "scope_size": scope_size,
                        "learning_goal": learning_goal,
                        "progress": progress,
                        "folder_structure": folder_structure,
                        "folder_structure_img_url": folder_structure_img_url,
                        "package_manager": package_manager,
                    }
                },
                status_code=400
            )

    # Clean up empty strings to None
    description = description.strip() if description and description.strip() else None
    project_type = project_type.strip() if project_type and project_type.strip() else None
    primary_language = primary_language.strip() if primary_language and primary_language.strip() else None
    stack = stack.strip() if stack and stack.strip() else None
    repo_url = repo_url.strip() if repo_url and repo_url.strip() else None
    scope_size = scope_size.strip() if scope_size and scope_size.strip() else None
    learning_goal = learning_goal.strip() if learning_goal and learning_goal.strip() else None
    folder_structure = folder_structure.strip() if folder_structure and folder_structure.strip() else None
    folder_structure_img_url = folder_structure_img_url.strip() if folder_structure_img_url and folder_structure_img_url.strip() else None
    package_manager = package_manager.strip() if package_manager and package_manager.strip() else None
    
    try:
        # Create the project
        project_id = await models.create_project(
            name=name.strip(),
            description=description,
            status=status,
            project_type=project_type,
            primary_language=primary_language,
            stack=stack,
            repo_url=repo_url,
            local_path=None,
            scope_size=scope_size,
            learning_goal=learning_goal,
            progress=max(0, min(100, progress or 0)),
            folder_structure=folder_structure,
            folder_structure_img_url=folder_structure_img_url,
            package_manager=package_manager,
        )
        
        # Redirect to the new project's detail page
        return RedirectResponse(url=f"/projects/{project_id}", status_code=303)
        
    except Exception as e:
        return templates.TemplateResponse(
            request,
            "project_form.html",
            {
                "request": request,
                "error": f"Error creating project: {str(e)}",
                "form_data": {
                    "name": name,
                    "description": description,
                    "status": status,
                    "project_type": project_type,
                    "primary_language": primary_language,
                    "stack": stack,
                    "repo_url": repo_url,
                    "scope_size": scope_size,
                    "learning_goal": learning_goal,
                    "progress": progress,
                    "folder_structure": folder_structure,
                    "folder_structure_img_url": folder_structure_img_url,
                    "package_manager": package_manager,
                }
            },
            status_code=500
        )


@app.get("/projects/{project_id}/edit", response_class=HTMLResponse)
async def project_edit_form(request: Request, project_id: int):
    """Show the project edit form."""
    project = await models.get_project(project_id)

    if not project:
        return templates.TemplateResponse(
            request,
            "error.html",
            {
                "request": request,
                "error": f"Project {project_id} not found"
            },
            status_code=404
        )

    return templates.TemplateResponse(
        request,
        "project_edit.html",
        {
            "request": request,
            "error": None,
            "form_data": project,
            "project": project
        }
    )


@app.post("/projects/{project_id}/edit")
async def project_update(
    request: Request,
    project_id: int,
    name: str = Form(...),
    description: Optional[str] = Form(None),
    status: str = Form("idea"),
    project_type: Optional[str] = Form(None),
    primary_language: Optional[str] = Form(None),
    stack: Optional[str] = Form(None),
    repo_url: Optional[str] = Form(None),
    scope_size: Optional[str] = Form(None),
    learning_goal: Optional[str] = Form(None),
    progress: Optional[int] = Form(0),
    folder_structure: Optional[str] = Form(None),
    folder_structure_img_url: Optional[str] = Form(None),
    package_manager: Optional[str] = Form(None),
):  
    """Handle project edit form submission."""
    project = await models.get_project(project_id)
    if not project:
        return templates.TemplateResponse(
            request,
            "error.html",
            {
                "request": request,
                "error": f"Project {project_id} not found"
            },
            status_code=404
        )

    if not name or not name.strip():
        return templates.TemplateResponse(
            request,
            "project_edit.html",
            {
                "request": request,
                "error": "Project name is required",
                "form_data": {
                    "id": project_id,
                    "name": name,
                    "description": description,
                    "status": status,
                    "project_type": project_type,
                    "primary_language": primary_language,
                    "stack": stack,
                    "repo_url": repo_url,
                    "scope_size": scope_size,
                    "learning_goal": learning_goal,
                    "progress": progress,
                    "folder_structure": folder_structure,
                    "folder_structure_img_url": folder_structure_img_url,
                    "package_manager": package_manager,
                },
                "project": project
            },
            status_code=400
        )

    if repo_url and repo_url.strip():
        repo_url = repo_url.strip()
        if not (repo_url.startswith("http://") or repo_url.startswith("https://") or repo_url.startswith("git@")):
            return templates.TemplateResponse(
                request,
                "project_edit.html",
                {
                    "request": request,
                    "error": "Repository URL must start with http://, https://, or git@",
                    "form_data": {
                        "id": project_id,
                        "name": name,
                        "description": description,
                        "status": status,
                        "project_type": project_type,
                        "primary_language": primary_language,
                        "stack": stack,
                        "repo_url": repo_url,
                        "scope_size": scope_size,
                        "learning_goal": learning_goal,
                        "progress": progress,
                        "folder_structure": folder_structure,
                        "folder_structure_img_url": folder_structure_img_url,
                        "package_manager": package_manager,
                    },
                    "project": project
                },
                status_code=400
            )

    description = description.strip() if description and description.strip() else None
    project_type = project_type.strip() if project_type and project_type.strip() else None
    primary_language = primary_language.strip() if primary_language and primary_language.strip() else None
    stack = stack.strip() if stack and stack.strip() else None
    repo_url = repo_url.strip() if repo_url and repo_url.strip() else None
    scope_size = scope_size.strip() if scope_size and scope_size.strip() else None
    learning_goal = learning_goal.strip() if learning_goal and learning_goal.strip() else None
    folder_structure = folder_structure.strip() if folder_structure and folder_structure.strip() else None
    folder_structure_img_url = folder_structure_img_url.strip() if folder_structure_img_url and folder_structure_img_url.strip() else None
    package_manager = package_manager.strip() if package_manager and package_manager.strip() else None

    try:
        updated = await models.update_project(
            project_id,
            name=name.strip(),
            description=description,
            status=status,
            project_type=project_type,
            primary_language=primary_language,
            stack=stack,
            repo_url=repo_url,
            local_path=None,
            scope_size=scope_size,
            learning_goal=learning_goal,
            progress=max(0, min(100, progress or 0)),
            folder_structure=folder_structure,
            folder_structure_img_url=folder_structure_img_url,
            package_manager=package_manager,
        )

        if not updated:
            return templates.TemplateResponse(
                request,
                "project_edit.html",
                {
                    "request": request,
                    "error": "No changes were saved",
                    "form_data": {
                        "id": project_id,
                        "name": name,
                        "description": description,
                        "status": status,
                        "project_type": project_type,
                        "primary_language": primary_language,
                        "stack": stack,
                        "repo_url": repo_url,
                        "scope_size": scope_size,
                        "learning_goal": learning_goal,
                        "progress": progress,
                        "folder_structure": folder_structure,
                        "folder_structure_img_url": folder_structure_img_url,
                        "package_manager": package_manager,
                    },
                    "project": project
                },
                status_code=400
            )

        return _redirect_to_project(project_id)

    except Exception as e:
        return templates.TemplateResponse(
            request,
            "project_edit.html",
            {
                "request": request,
                "error": f"Error updating project: {str(e)}",
                "form_data": {
                    "id": project_id,
                    "name": name,
                    "description": description,
                    "status": status,
                    "project_type": project_type,
                    "primary_language": primary_language,
                    "stack": stack,
                    "repo_url": repo_url,
                    "scope_size": scope_size,
                    "learning_goal": learning_goal,
                    "progress": progress,
                    "folder_structure": folder_structure,
                    "folder_structure_img_url": folder_structure_img_url,
                    "package_manager": package_manager,
                },
                "project": project
            },
            status_code=500
        )


@app.get("/projects/{project_id}", response_class=HTMLResponse)
async def project_detail(request: Request, project_id: int):
    """Show detailed view of a single project."""
    project = await models.get_project(project_id)
    
    if not project:
        return templates.TemplateResponse(
            request,
            "error.html",
            {
                "request": request,
                "error": f"Project {project_id} not found"
            },
            status_code=404
        )
    
    # Update last viewed timestamp
    try:
        await models.update_last_worked(project_id)
        # Refresh project data to get updated timestamp
        project = await models.get_project(project_id)
    except Exception as e:
        # Don't fail the request if touch fails, just log it
        print(f"Warning: Failed to update last_worked_at: {e}")
    
    # Get tags and notes via async client
    project_tags = await models.list_project_tags(project_id)
    notes = await models.list_notes(project_id)
    
    screenshots = await get_project_screenshots(project_id)

    # Fetch stored README snapshot (if any) and render as HTML
    readme_html = None
    readme_meta = None
    try:
        readme_snapshot = await models.get_readme_snapshot(project_id)
        if readme_snapshot:
            readme_html = _render_markdown(readme_snapshot.get("content", ""))
            readme_meta = {
                "source_ref": readme_snapshot.get("source_ref"),
                "fetched_at": readme_snapshot.get("fetched_at"),
            }
    except Exception as e:
        print(f"Warning: Failed to fetch README snapshot: {e}")

    return templates.TemplateResponse(
        request,
        "project_detail.html",
        {
            "request": request,
            "project": project,
            "tags": project_tags,
            "notes": notes,
            "screenshots": screenshots,
            "readme_html": readme_html,
            "readme_meta": readme_meta,
        }
    )


@app.post("/projects/{project_id}/delete")
async def project_delete(project_id: int):
    """Delete a project."""
    try:
        await models.delete_project(project_id)
        return RedirectResponse(url="/projects", status_code=303)
    except Exception as e:
        return RedirectResponse(url="/projects", status_code=303)


@app.post("/projects/{project_id}/readme/attach")
async def project_readme_attach(request: Request, project_id: int):
    """Attach or refresh README snapshot from the project's GitHub repository."""
    try:
        await models.attach_readme(project_id)
        return _redirect_to_project(project_id)
    except Exception as e:
        error_msg = str(e)
        # Extract API error detail if present
        if "API error:" in error_msg:
            error_msg = error_msg.split("API error:", 1)[-1].strip()
        return templates.TemplateResponse(
            request,
            "error.html",
            {"request": request, "error": f"Could not attach README: {error_msg}"},
            status_code=400,
        )


@app.post("/projects/{project_id}/readme/delete")
async def project_readme_delete(request: Request, project_id: int):
    """Remove the stored README snapshot for a project."""
    try:
        await models.delete_readme_snapshot(project_id)
        return _redirect_to_project(project_id)
    except Exception as e:
        return _redirect_to_project(project_id)


@app.post("/projects/{project_id}/screenshots")
async def project_upload_screenshot(
    request: Request,
    project_id: int,
    file: UploadFile = File(...)
):
    """Proxy screenshot upload to the API server."""
    try:
        contents = await file.read()
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{API_ENDPOINT}/api/projects/{project_id}/screenshots",
                files={"file": (file.filename, contents, file.content_type)},
                headers=_api_auth_headers(),
            )
            response.raise_for_status()
        return _redirect_to_project(project_id)
    except httpx.HTTPStatusError as e:
        detail = e.response.json().get("detail", str(e)) if e.response.content else str(e)
        return templates.TemplateResponse(
            request,
            "error.html", {"request": request, "error": detail}, status_code=e.response.status_code
        )
    except Exception as e:
        return templates.TemplateResponse(
            request,
            "error.html", {"request": request, "error": f"Error uploading screenshot: {e}"}, status_code=500
        )


@app.post("/projects/{project_id}/screenshots/{filename}/delete")
async def project_delete_screenshot(
    request: Request,
    project_id: int,
    filename: str
):
    """Proxy screenshot deletion to the API server."""
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.delete(
                f"{API_ENDPOINT}/api/projects/{project_id}/screenshots/{filename}",
                headers=_api_auth_headers(),
            )
            response.raise_for_status()
        return _redirect_to_project(project_id)
    except httpx.HTTPStatusError as e:
        detail = e.response.json().get("detail", str(e)) if e.response.content else str(e)
        return templates.TemplateResponse(
            request,
            "error.html", {"request": request, "error": detail}, status_code=e.response.status_code
        )
    except Exception as e:
        return templates.TemplateResponse(
            request,
            "error.html", {"request": request, "error": f"Error deleting screenshot: {e}"}, status_code=500
        )


@app.get("/tags", response_class=HTMLResponse)
async def tags_list(request: Request):
    """Browse all tags."""
    all_tags = await models.list_all_tags()

    return templates.TemplateResponse(
        request,
        "tags.html",
        {
            "request": request,
            "tags": all_tags
        }
    )


@app.get("/graph", response_class=HTMLResponse)
async def graph_view(request: Request):
    """Full project dependency graph visualization."""
    return templates.TemplateResponse(
        request,
        "graph.html",
        {
            "request": request
        }
    )


@app.get("/analytics", response_class=HTMLResponse)
async def analytics_view(request: Request):
    """Charts and analytics dashboard."""
    try:
        analytics_data = await models.get_analytics()
    except Exception as e:
        print(f"Warning: Failed to fetch analytics data: {e}")
        analytics_data = {
            "summary": {"total": 0, "active": 0, "ideas": 0, "paused": 0, "archived": 0, "avg_progress": 0},
            "by_status": [], "by_language": [], "by_type": [],
            "activity_over_time": [], "progress_distribution": [], "by_tag": [],
        }

    return templates.TemplateResponse(
        request,
        "analytics.html",
        {
            "request": request,
            "analytics": analytics_data,
        }
    )


@app.get("/kanban", response_class=HTMLResponse)
async def kanban_board(request: Request):
    """Kanban board view - projects organized by status columns."""
    all_projects = await models.list_projects()

    columns = {
        "idea": [],
        "active": [],
        "paused": [],
        "archived": [],
    }

    for project in all_projects:
        status = project.get("status", "idea")
        if status in columns:
            columns[status].append(project)

    return templates.TemplateResponse(
        request,
        "kanban.html",
        {
            "request": request,
            "columns": columns,
        }
    )


# =========================
# Template Routes
# =========================

@app.get("/templates", response_class=HTMLResponse)
async def templates_list(request: Request):
    """Manage project templates."""
    all_templates = await models.list_templates()
    return templates.TemplateResponse(
        request,
        "templates.html",
        {
            "request": request,
            "templates": all_templates,
        }
    )


@app.post("/templates/new")
async def template_create(
    request: Request,
    name: str = Form(...),
    description: Optional[str] = Form(None),
    default_status: str = Form("idea"),
    default_project_type: Optional[str] = Form(None),
    default_primary_language: Optional[str] = Form(None),
    default_stack: Optional[str] = Form(None),
    default_scope_size: Optional[str] = Form(None),
    default_learning_goal: Optional[str] = Form(None),
    default_tags: Optional[str] = Form(None),
):
    """Create a new project template."""
    def clean(v):
        return v.strip() if v and v.strip() else None

    try:
        await models.create_template(
            name=name.strip(),
            description=clean(description),
            default_status=default_status or "idea",
            default_project_type=clean(default_project_type),
            default_primary_language=clean(default_primary_language),
            default_stack=clean(default_stack),
            default_scope_size=clean(default_scope_size),
            default_learning_goal=clean(default_learning_goal),
            default_tags=clean(default_tags),
        )
    except Exception as e:
        all_templates = await models.list_templates()
        return templates.TemplateResponse(
            request,
            "templates.html",
            {"request": request, "templates": all_templates, "error": str(e)},
            status_code=500,
        )
    return RedirectResponse(url="/templates", status_code=303)


@app.post("/templates/{template_id}/delete")
async def template_delete(template_id: int):
    """Delete a project template."""
    await models.delete_template(template_id)
    return RedirectResponse(url="/templates", status_code=303)


# =========================
# Tasks Routes
# =========================

@app.get("/tasks", response_class=HTMLResponse)
async def tasks_list(
    request: Request,
    note_type: str = None,
    project_id: int = None,
    task_status: str = "active",
):
    """Cross-project task/note listing page."""
    # "all" is the UI sentinel for no status filter
    status_filter = None if task_status == "all" else task_status
    tasks = await models.list_all_notes(
        note_type=note_type,
        project_id=project_id,
        task_status=status_filter,
    )
    all_projects = await models.list_projects()
    return templates.TemplateResponse(
        request,
        "tasks.html",
        {
            "request": request,
            "tasks": tasks,
            "all_projects": all_projects,
            "current_type": note_type,
            "current_project_id": project_id,
            "current_task_status": task_status,
        },
    )


@app.post("/tasks/{note_id}/status")
async def task_update_status(note_id: int, request: Request):
    """Update a task's status via JSON POST (called by the tasks page JS)."""
    body = await request.json()
    new_status = body.get("status")
    valid = {"active", "completed", "archived"}
    if new_status not in valid:
        return JSONResponse({"error": "Invalid status"}, status_code=400)
    result = await models.update_note_status(note_id, new_status)
    if not result:
        return JSONResponse({"error": "Note not found"}, status_code=404)
    return JSONResponse({"ok": True, "status": new_status})


@app.post("/api/kanban/move")
async def kanban_move(request: Request):
    """Update a project's status via drag-and-drop on the kanban board."""
    body = await request.json()
    project_id = body.get("project_id")
    new_status = body.get("status")

    valid_statuses = {"idea", "active", "paused", "archived"}
    if not project_id or new_status not in valid_statuses:
        return JSONResponse(
            {"error": "Invalid project_id or status"},
            status_code=400
        )

    try:
        updated = await models.update_project(int(project_id), status=new_status)
        if not updated:
            return JSONResponse(
                {"error": "Failed to update project"},
                status_code=500
            )
        return JSONResponse({"ok": True, "project_id": project_id, "status": new_status})
    except Exception:
        logger.exception("Kanban status update failed")
        return JSONResponse(
            {"error": "Failed to update project"},
            status_code=500
        )


# =========================
# Health Check
# =========================

@app.get("/health")
async def health_check():
    """Simple health check endpoint."""
    return {"status": "ok", "app": "ContextGrid"}


@app.get("/diagrams", response_class=HTMLResponse)
async def diagrams_view(request: Request):
    """Mermaid diagram overview page."""
    return templates.TemplateResponse(request, "diagrams.html", {"request": request})


if __name__ == "__main__":
    import uvicorn
    # Loopback only: this UI has no login and forwards requests to the API.
    uvicorn.run(app, host="127.0.0.1", port=8081)
