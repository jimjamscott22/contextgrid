"""
ContextGrid API Server
FastAPI application providing REST API for project management
"""

from fastapi import FastAPI, HTTPException, Query, UploadFile, File, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager
from typing import Optional, Dict, List, Tuple
import re
import sys
import time
from pathlib import Path

import httpx

# Add project root to path for imports to work when running directly
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from api.models import (
    ProjectCreate, ProjectUpdate, ProjectResponse, ProjectListResponse,
    NoteCreate, NoteResponse, NoteListResponse, NoteStatusUpdate,
    TagCreate, TagResponse, TagListResponse, TagSimple,
    HealthResponse, MessageResponse, TouchResponse,
    LoginRequest, SessionResponse,
    RelationshipCreate, RelationshipResponse, RelationshipListResponse,
    GraphNode, GraphEdge, GraphDataResponse,
    ActivityDay, ActivityStreakResponse, ActivityHeatmapResponse,
    LinkCreate, LinkResponse, LinkListResponse,
    CommandCreate, CommandResponse, CommandListResponse,
    PackageCreate, PackageUpdate, PackageResponse, PackageListResponse,
    ProjectTaskCreate, ProjectTaskResponse, ProjectTaskListResponse,
    TemplateCreate, TemplateUpdate, TemplateResponse, TemplateListResponse,
    AnalyticsChartItem, AnalyticsSummary, AnalyticsResponse,
    ScreenshotResponse, ScreenshotListResponse, CoverRequest,
    TaskNoteResponse, TaskListResponse,
    MermaidResponse,
    ReadmeSnapshotResponse, ReadmeAttachResponse,
    GitHubRepoPreview, GitHubRepositoryList,
)
from api.github import GitHubError, fetch_repo_preview, fetch_owned_repositories
from api.github import parse_github_url as _parse_github_url
from api.config import config
from api.middleware import RequestTimingMiddleware
from api.auth_middleware import BearerTokenAuthMiddleware
from api.auth_session import (
    SESSION_COOKIE, SESSION_SECONDS, create_session, is_correct_token, is_valid_session,
)
from api import db
from src.utils.paths import get_base_dir
from src.utils.request_guard import RequestGuardMiddleware


MAX_PROJECT_LIST_LIMIT = 50


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize database on startup."""
    try:
        # Validate configuration
        is_valid, error = config.validate()
        if not is_valid:
            message = f"Configuration error: {error}"
            print(message, file=sys.stderr)
            raise RuntimeError(message)

        # Test database connection
        success, error = db.test_connection()
        if not success:
            message = f"Database connection failed: {error}"
            print(message, file=sys.stderr)
            raise RuntimeError(message)

        # Initialize schema
        db.initialize_database()
        print("Database initialized successfully")
    except Exception as e:
        if not isinstance(e, RuntimeError):
            print(f"Startup error: {e}", file=sys.stderr)
        raise

    yield


# Initialize FastAPI app
app = FastAPI(
    title="ContextGrid API",
    description="REST API for personal project tracking and management",
    version="1.0.0",
    lifespan=lifespan
)

# Serve uploaded screenshots as static files
config.UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(get_base_dir() / "web" / "static")), name="static")
app.mount("/uploads", StaticFiles(directory=str(config.UPLOADS_DIR)), name="uploads")

# Innermost relative to CORS: records full handler + DB time
app.add_middleware(RequestTimingMiddleware)

app.add_middleware(BearerTokenAuthMiddleware)

# Add CORS middleware for web UI
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Added last so it is outermost and runs before CORS, auth and routing.
app.add_middleware(
    RequestGuardMiddleware,
    allowed_hosts=config.ALLOWED_HOSTS,
    allowed_origins=config.ALLOWED_ORIGINS,
)


# =========================
# Startup and Health Check
# =========================

@app.get("/api/health", response_model=HealthResponse)
def health_check():
    """Health check endpoint."""
    success, error = db.test_connection()
    
    if success:
        return HealthResponse(
            status="ok",
            message="API server and database are healthy"
        )
    else:
        raise HTTPException(
            status_code=503,
            detail=f"Database connection failed: {error}"
        )


# =========================
# Browser Sign-in
# =========================

@app.get("/api/auth/session", response_model=SessionResponse)
def get_session(request: Request, response: Response):
    """Report whether sign-in is needed, and whether this browser has done it."""
    response.headers["Cache-Control"] = "no-store"
    if not config.API_TOKEN:
        return SessionResponse(auth_required=False, authenticated=True)
    cookie = request.cookies.get(SESSION_COOKIE, "")
    return SessionResponse(
        auth_required=True,
        authenticated=is_valid_session(cookie, config.API_TOKEN, time.time()),
    )


@app.post("/api/auth/login", response_model=SessionResponse)
def login(body: LoginRequest, request: Request, response: Response):
    """Exchange API_TOKEN for a session cookie that page scripts cannot read."""
    if not config.API_TOKEN:
        return SessionResponse(auth_required=False, authenticated=True)
    if not is_correct_token(body.token, config.API_TOKEN):
        raise HTTPException(status_code=401, detail="That token is not correct.")
    response.set_cookie(
        SESSION_COOKIE,
        create_session(config.API_TOKEN, time.time()),
        max_age=SESSION_SECONDS,
        httponly=True,
        samesite="strict",
        # Browsers drop Secure cookies on plain-HTTP LAN addresses.
        secure=request.url.scheme == "https",
    )
    return SessionResponse(auth_required=True, authenticated=True)


@app.post("/api/auth/logout", response_model=MessageResponse)
def logout(response: Response):
    """Remove this browser's session cookie."""
    response.delete_cookie(SESSION_COOKIE, httponly=True, samesite="strict")
    return MessageResponse(message="Signed out")


# =========================
# Project Endpoints
# =========================

@app.get("/api/projects", response_model=ProjectListResponse)
def list_projects(
    status: Optional[str] = Query(None, pattern="^(idea|active|paused|archived)$"),
    tag: Optional[str] = Query(None),
    search: Optional[str] = Query(None, max_length=200),
    limit: Optional[int] = Query(None, ge=1),
    offset: Optional[int] = Query(None, ge=0),
    sort_by: str = Query("last_worked_at", pattern="^(name|created_at|last_worked_at|status)$"),
    sort_order: str = Query("desc", pattern="^(asc|desc)$"),
    include_archived: bool = Query(False)
):
    """
    List all projects with optional filtering and pagination.
    
    Query Parameters:
    - status: Filter by status (idea, active, paused, archived)
    - tag: Filter by tag name
    - search: Case-insensitive substring match on name or description
    - limit: Maximum number of results
    - offset: Number of results to skip
    - sort_by: Field to sort by
    - sort_order: Sort order (asc or desc)
    - include_archived: Whether to include archived projects (default: false)
    """
    try:
        if limit is not None:
            limit = min(limit, MAX_PROJECT_LIST_LIMIT)

        search_term = search.strip() if search and search.strip() else None

        projects = db.list_projects(
            status=status,
            tag=tag,
            limit=limit,
            offset=offset,
            sort_by=sort_by,
            sort_order=sort_order,
            include_archived=include_archived,
            search=search_term,
        )
        total = db.count_projects(
            status=status,
            tag=tag,
            include_archived=include_archived,
            search=search_term,
        )

        return ProjectListResponse(
            projects=projects,
            total=total
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/projects/{project_id}", response_model=ProjectResponse)
def get_project(project_id: int):
    """Get a single project by ID."""
    try:
        project = db.get_project(project_id)
        
        if not project:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
        
        return project
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/projects", response_model=ProjectResponse, status_code=201)
def create_project(project: ProjectCreate):
    """Create a new project."""
    try:
        project_id = db.create_project(
            name=project.name,
            description=project.description,
            status=project.status,
            project_type=project.project_type,
            primary_language=project.primary_language,
            stack=project.stack,
            repo_url=project.repo_url,
            local_path=project.local_path,
            scope_size=project.scope_size,
            learning_goal=project.learning_goal,
            folder_structure=project.folder_structure,
            folder_structure_img_url=project.folder_structure_img_url,
            package_manager=project.package_manager,
            project_group=project.project_group,
        )
        
        # Fetch and return the created project
        created_project = db.get_project(project_id)
        return created_project
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/api/projects/{project_id}", response_model=ProjectResponse)
def update_project(project_id: int, project: ProjectUpdate):
    """Update a project."""
    try:
        # Check if project exists
        existing = db.get_project(project_id)
        if not existing:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
        
        # Build update dict from explicitly provided fields so nullable fields
        # (such as package_manager) can be cleared with null/empty values while
        # omitted fields and non-nullable columns remain protected.
        non_nullable_fields = {"name", "status", "progress"}
        updates = {
            k: v
            for k, v in project.model_dump(exclude_unset=True).items()
            if v is not None or k not in non_nullable_fields
        }
        if "package_manager" in updates and isinstance(updates["package_manager"], str):
            updates["package_manager"] = updates["package_manager"].strip() or None
        
        if updates:
            success = db.update_project(project_id, **updates)
            if not success:
                raise HTTPException(status_code=500, detail="Failed to update project")
        
        # Fetch and return the updated project
        updated_project = db.get_project(project_id)
        return updated_project
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/projects/{project_id}", response_model=MessageResponse)
def delete_project(project_id: int):
    """Delete a project."""
    try:
        success = db.delete_project(project_id)
        
        if not success:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
        
        return MessageResponse(message=f"Project {project_id} deleted successfully")
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/projects/{project_id}/touch", response_model=TouchResponse)
def touch_project(project_id: int):
    """Update the last_worked_at timestamp for a project."""
    try:
        success, timestamp = db.update_last_worked(project_id)
        
        if not success:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
        
        return TouchResponse(
            message=f"Updated last_worked_at for project {project_id}",
            last_worked_at=timestamp
        )
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# =========================
# Tag Endpoints
# =========================

@app.get("/api/tags", response_model=TagListResponse)
def list_tags():
    """List all tags with project counts."""
    try:
        tags = db.list_all_tags()
        return TagListResponse(tags=tags, total=len(tags))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/projects/{project_id}/tags", response_model=list[TagSimple])
def get_project_tags(project_id: int):
    """Get all tags for a specific project."""
    try:
        # Check if project exists
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
        
        tag_names = db.list_project_tags(project_id)
        return [TagSimple(name=name) for name in tag_names]
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/projects/{project_id}/tags", response_model=MessageResponse, status_code=201)
def add_tag_to_project(project_id: int, tag: TagCreate):
    """Add a tag to a project."""
    try:
        # Check if project exists
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
        
        # Normalize tag name (lowercase, strip whitespace)
        tag_name = tag.name.strip().lower()
        
        added = db.add_tag_to_project(project_id, tag_name)
        
        if added:
            return MessageResponse(message=f"Tag '{tag_name}' added to project {project_id}")
        else:
            return MessageResponse(message=f"Tag '{tag_name}' already exists on project {project_id}")
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/projects/{project_id}/tags/{tag_name}", response_model=MessageResponse)
def remove_tag_from_project(project_id: int, tag_name: str):
    """Remove a tag from a project."""
    try:
        # Normalize tag name
        tag_name = tag_name.strip().lower()
        
        removed = db.remove_tag_from_project(project_id, tag_name)
        
        if not removed:
            raise HTTPException(
                status_code=404,
                detail=f"Tag '{tag_name}' not found on project {project_id}"
            )
        
        return MessageResponse(message=f"Tag '{tag_name}' removed from project {project_id}")
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# =========================
# Note Endpoints
# =========================

@app.get("/api/projects/{project_id}/notes", response_model=NoteListResponse)
def get_project_notes(project_id: int):
    """Get all notes for a project."""
    try:
        # Check if project exists
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
        
        notes = db.list_notes(project_id)
        return NoteListResponse(notes=notes, total=len(notes))
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/projects/{project_id}/notes", response_model=NoteResponse, status_code=201)
def create_note(project_id: int, note: NoteCreate):
    """Create a new note for a project."""
    try:
        # Check if project exists
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
        
        note_id = db.create_note(
            project_id=project_id,
            content=note.content,
            note_type=note.note_type
        )
        
        # Fetch and return the created note
        created_note = db.get_note(note_id)
        return created_note
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/notes/{note_id}", response_model=NoteResponse)
def get_note(note_id: int):
    """Get a single note by ID."""
    try:
        note = db.get_note(note_id)
        
        if not note:
            raise HTTPException(status_code=404, detail=f"Note {note_id} not found")
        
        return note
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/api/notes/{note_id}", response_model=NoteResponse)
def update_note(note_id: int, note: NoteCreate):
    """Update a note by ID."""
    try:
        # Check if note exists
        existing_note = db.get_note(note_id)
        if not existing_note:
            raise HTTPException(status_code=404, detail=f"Note {note_id} not found")
        
        # Update the note
        success = db.update_note(note_id, content=note.content, note_type=note.note_type)
        
        if not success:
            raise HTTPException(status_code=500, detail="Failed to update note")
        
        # Fetch and return the updated note
        updated_note = db.get_note(note_id)
        return updated_note
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/tasks", response_model=TaskListResponse)
def get_all_tasks(
    note_type: Optional[str] = None,
    project_id: Optional[int] = None,
    task_status: Optional[str] = None,
    limit: int = 100,
):
    """List notes/tasks across all projects with optional filtering."""
    try:
        tasks = db.list_all_notes(
            note_type=note_type,
            project_id=project_id,
            task_status=task_status,
            limit=limit,
        )
        return TaskListResponse(tasks=tasks, total=len(tasks))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.patch("/api/notes/{note_id}/status", response_model=NoteResponse)
def update_note_status(note_id: int, body: NoteStatusUpdate):
    """Update the task_status of a note (active / completed / archived)."""
    try:
        existing = db.get_note(note_id)
        if not existing:
            raise HTTPException(status_code=404, detail=f"Note {note_id} not found")

        success = db.update_note_status(note_id, body.status)
        if not success:
            raise HTTPException(status_code=500, detail="Failed to update note status")

        return db.get_note(note_id)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/notes/{note_id}", response_model=MessageResponse)
def delete_note(note_id: int):
    """Delete a note by ID."""
    try:
        success = db.delete_note(note_id)

        if not success:
            raise HTTPException(status_code=404, detail=f"Note {note_id} not found")

        return MessageResponse(message=f"Note {note_id} deleted successfully")

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# =========================
# Relationship Endpoints
# =========================

@app.get("/api/projects/{project_id}/relationships", response_model=RelationshipListResponse)
def get_project_relationships(project_id: int):
    """Get all relationships for a specific project (both outgoing and incoming)."""
    try:
        # Check if project exists
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

        relationships = db.list_project_relationships(project_id)
        return RelationshipListResponse(relationships=relationships, total=len(relationships))

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/projects/{project_id}/relationships", response_model=RelationshipResponse, status_code=201)
def create_relationship(project_id: int, relationship: RelationshipCreate):
    """Create a new relationship from this project to another."""
    try:
        # Check if source project exists
        source_project = db.get_project(project_id)
        if not source_project:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

        # Check if target project exists
        target_project = db.get_project(relationship.target_project_id)
        if not target_project:
            raise HTTPException(status_code=404, detail=f"Target project {relationship.target_project_id} not found")

        # Prevent self-relationships
        if project_id == relationship.target_project_id:
            raise HTTPException(status_code=400, detail="Cannot create relationship to self")

        # Check if relationship already exists
        if db.relationship_exists(project_id, relationship.target_project_id, relationship.relationship_type):
            raise HTTPException(status_code=409, detail="Relationship already exists")

        # Create the relationship
        relationship_id = db.create_relationship(
            source_project_id=project_id,
            target_project_id=relationship.target_project_id,
            relationship_type=relationship.relationship_type
        )

        # Fetch and return the created relationship
        created_relationship = db.get_relationship(relationship_id)
        return created_relationship

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/relationships/{relationship_id}", response_model=MessageResponse)
def delete_relationship(relationship_id: int):
    """Delete a relationship by ID."""
    try:
        success = db.delete_relationship(relationship_id)

        if not success:
            raise HTTPException(status_code=404, detail=f"Relationship {relationship_id} not found")

        return MessageResponse(message=f"Relationship {relationship_id} deleted successfully")

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# =========================
# Activity / Heatmap Endpoints
# =========================

@app.get("/api/activity/heatmap", response_model=ActivityHeatmapResponse)
def get_activity_heatmap(
    days: int = Query(365, ge=30, le=730)
):
    """
    Get activity heatmap data.

    Query Parameters:
    - days: Number of days of history to include (default: 365, min: 30, max: 730)
    """
    try:
        activity_data = db.get_activity_heatmap(days=days)
        streak_data = db.get_activity_streak()

        return ActivityHeatmapResponse(
            days=[ActivityDay(**day) for day in activity_data],
            streak=ActivityStreakResponse(**streak_data)
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# =========================
# Graph Data Endpoints
# =========================

@app.get("/api/graph", response_model=GraphDataResponse)
def get_full_graph(include_inferred: bool = Query(True)):
    """
    Get full graph data for visualization.

    Query Parameters:
    - include_inferred: Whether to include auto-inferred relationships (default: True)
    """
    try:
        graph_data = db.get_graph_data()

        # Build nodes
        nodes = [
            GraphNode(
                id=p['id'],
                label=p['name'],
                status=p['status'],
                project_type=p.get('project_type'),
                primary_language=p.get('primary_language')
            )
            for p in graph_data['nodes']
        ]

        # Build explicit edges
        edges = [
            GraphEdge(
                source=e['source_project_id'],
                target=e['target_project_id'],
                relationship_type=e['relationship_type'],
                is_inferred=False
            )
            for e in graph_data['explicit_edges']
        ]

        # Add inferred edges if requested
        if include_inferred:
            inferred_edges = _compute_inferred_edges(graph_data['nodes'])
            edges.extend(inferred_edges)

        return GraphDataResponse(nodes=nodes, edges=edges)

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/projects/{project_id}/graph", response_model=GraphDataResponse)
def get_project_graph(project_id: int, include_inferred: bool = Query(True)):
    """
    Get graph data for a specific project and its related projects.

    Returns the project and all directly connected projects (1 hop).
    """
    try:
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

        # Get explicit relationships
        relationships = db.list_project_relationships(project_id)

        # Collect connected project IDs
        connected_ids = {project_id}
        for rel in relationships:
            connected_ids.add(rel['target_project_id'])

        # Get inferred connections if requested
        inferred_edges = []
        if include_inferred:
            # Projects sharing tags
            tag_matches = db.get_projects_sharing_tags(project_id)
            for match in tag_matches:
                connected_ids.add(match['id'])
                inferred_edges.append(GraphEdge(
                    source=project_id,
                    target=match['id'],
                    relationship_type='shared_tags',
                    is_inferred=True
                ))

            # Projects with same language
            if project.get('primary_language'):
                lang_matches = db.get_projects_by_language(project['primary_language'], project_id)
                for match in lang_matches:
                    connected_ids.add(match['id'])
                    # Avoid duplicate edges
                    if not any(e.target == match['id'] and e.relationship_type == 'same_language' for e in inferred_edges):
                        inferred_edges.append(GraphEdge(
                            source=project_id,
                            target=match['id'],
                            relationship_type='same_language',
                            is_inferred=True
                        ))

        # Build nodes for all connected projects
        nodes = []
        for pid in connected_ids:
            p = db.get_project(pid)
            if p:
                nodes.append(GraphNode(
                    id=p['id'],
                    label=p['name'],
                    status=p['status'],
                    project_type=p.get('project_type'),
                    primary_language=p.get('primary_language')
                ))

        # Build explicit edges
        explicit_edges = [
            GraphEdge(
                source=project_id if rel['direction'] == 'outgoing' else rel['target_project_id'],
                target=rel['target_project_id'] if rel['direction'] == 'outgoing' else project_id,
                relationship_type=rel['relationship_type'],
                is_inferred=False
            )
            for rel in relationships
        ]

        edges = explicit_edges + inferred_edges

        return GraphDataResponse(nodes=nodes, edges=edges)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# =========================
# Project Link Endpoints
# =========================

@app.get("/api/projects/{project_id}/links", response_model=LinkListResponse)
def get_project_links(project_id: int):
    """Get all resource links for a specific project."""
    try:
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

        links = db.list_project_links(project_id)
        return LinkListResponse(links=links, total=len(links))

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/projects/{project_id}/links", response_model=LinkResponse, status_code=201)
def create_project_link(project_id: int, link: LinkCreate):
    """Add a resource link to a project."""
    try:
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

        link_id = db.create_link(
            project_id=project_id,
            title=link.title,
            url=link.url,
            link_type=link.link_type
        )

        created_link = db.get_link(link_id)
        return created_link

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/links/{link_id}", response_model=MessageResponse)
def delete_link(link_id: int):
    """Delete a project link by ID."""
    try:
        success = db.delete_link(link_id)
        if not success:
            raise HTTPException(status_code=404, detail=f"Link {link_id} not found")
        return MessageResponse(message=f"Link {link_id} deleted successfully")

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# =========================
# Project Command Endpoints
# =========================

@app.get("/api/projects/{project_id}/commands", response_model=CommandListResponse)
def get_project_commands(project_id: int):
    """Get all commands for a specific project."""
    try:
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

        commands = db.list_project_commands(project_id)
        return CommandListResponse(commands=commands, total=len(commands))

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/projects/{project_id}/commands", response_model=CommandResponse, status_code=201)
def create_project_command(project_id: int, command: CommandCreate):
    """Add a command to a project."""
    try:
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

        command_id = db.create_command(
            project_id=project_id,
            label=command.label,
            command=command.command
        )

        created_command = db.get_command(command_id)
        return created_command

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/commands/{command_id}", response_model=MessageResponse)
def delete_command(command_id: int):
    """Delete a project command by ID."""
    try:
        success = db.delete_command(command_id)
        if not success:
            raise HTTPException(status_code=404, detail=f"Command {command_id} not found")
        return MessageResponse(message=f"Command {command_id} deleted successfully")

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# =========================
# Project Package Endpoints
# =========================

@app.get("/api/projects/{project_id}/packages", response_model=PackageListResponse)
def get_project_packages(project_id: int):
    """Get all packages for a specific project."""
    try:
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

        packages = db.list_project_packages(project_id)
        return PackageListResponse(packages=packages, total=len(packages))

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/projects/{project_id}/packages", response_model=PackageResponse, status_code=201)
def create_project_package(project_id: int, package: PackageCreate):
    """Add a package to a project."""
    try:
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

        cleaned_name = package.name.strip()
        if not cleaned_name:
            raise HTTPException(status_code=422, detail="Package name cannot be empty")

        package_id = db.create_package(
            project_id=project_id,
            name=cleaned_name,
            version=package.version.strip() if package.version else None,
            package_type=package.package_type,
            description=package.description.strip() if package.description else None,
        )

        created_package = db.get_package(package_id)
        return created_package

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/api/packages/{package_id}", response_model=PackageResponse)
def update_project_package(package_id: int, package: PackageUpdate):
    """Update a project package by ID."""
    try:
        existing = db.get_package(package_id)
        if not existing:
            raise HTTPException(status_code=404, detail=f"Package {package_id} not found")

        raw_updates = package.model_dump(exclude_unset=True)
        if "name" in raw_updates:
            cleaned_name = (raw_updates["name"] or "").strip()
            if not cleaned_name:
                raise HTTPException(status_code=422, detail="Package name cannot be empty")
            raw_updates["name"] = cleaned_name

        non_nullable_pkg_fields = {"name", "package_type"}
        updates = {
            k: v
            for k, v in raw_updates.items()
            if v is not None or k not in non_nullable_pkg_fields
        }
        if "version" in updates and isinstance(updates["version"], str):
            updates["version"] = updates["version"].strip() or None
        if "description" in updates and isinstance(updates["description"], str):
            updates["description"] = updates["description"].strip() or None

        if updates:
            db.update_package(package_id, **updates)

        updated_package = db.get_package(package_id)
        return updated_package

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/packages/{package_id}", response_model=MessageResponse)
def delete_project_package(package_id: int):
    """Delete a project package by ID."""
    try:
        success = db.delete_package(package_id)
        if not success:
            raise HTTPException(status_code=404, detail=f"Package {package_id} not found")
        return MessageResponse(message=f"Package {package_id} deleted successfully")

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# =========================
# Project Task Endpoints (checkable per-project tasks)
# =========================

@app.get("/api/projects/{project_id}/tasks", response_model=ProjectTaskListResponse)
def get_project_tasks(project_id: int):
    """Get all tasks for a specific project."""
    try:
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

        tasks = db.list_project_tasks(project_id)
        return ProjectTaskListResponse(tasks=tasks, total=len(tasks))

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/projects/{project_id}/tasks", response_model=ProjectTaskResponse, status_code=201)
def create_project_task(project_id: int, task: ProjectTaskCreate):
    """Add a task to a project."""
    try:
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

        task_id = db.create_task(project_id=project_id, title=task.title)
        created_task = db.get_task(task_id)
        return created_task

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.patch("/api/project-tasks/{task_id}/toggle", response_model=ProjectTaskResponse)
def toggle_project_task(task_id: int):
    """Toggle a task's completion status."""
    try:
        updated = db.toggle_task(task_id)
        if not updated:
            raise HTTPException(status_code=404, detail=f"Task {task_id} not found")
        return updated

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/project-tasks/{task_id}", response_model=MessageResponse)
def delete_project_task(task_id: int):
    """Delete a project task by ID."""
    try:
        success = db.delete_task(task_id)
        if not success:
            raise HTTPException(status_code=404, detail=f"Task {task_id} not found")
        return MessageResponse(message=f"Task {task_id} deleted successfully")

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# =========================
# Project Template Endpoints
# =========================

@app.get("/api/templates", response_model=TemplateListResponse)
def list_templates():
    """List all project templates."""
    try:
        templates = db.list_templates()
        return TemplateListResponse(templates=templates, total=len(templates))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/templates/{template_id}", response_model=TemplateResponse)
def get_template(template_id: int):
    """Get a single project template by ID."""
    try:
        template = db.get_template(template_id)
        if not template:
            raise HTTPException(status_code=404, detail=f"Template {template_id} not found")
        return template
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/templates", response_model=TemplateResponse, status_code=201)
def create_template(template: TemplateCreate):
    """Create a new project template."""
    try:
        template_id = db.create_template(
            name=template.name,
            description=template.description,
            default_status=template.default_status,
            default_project_type=template.default_project_type,
            default_primary_language=template.default_primary_language,
            default_stack=template.default_stack,
            default_scope_size=template.default_scope_size,
            default_learning_goal=template.default_learning_goal,
            default_tags=template.default_tags
        )
        created = db.get_template(template_id)
        return created
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/api/templates/{template_id}", response_model=TemplateResponse)
def update_template(template_id: int, template: TemplateUpdate):
    """Update a project template."""
    try:
        existing = db.get_template(template_id)
        if not existing:
            raise HTTPException(status_code=404, detail=f"Template {template_id} not found")

        updates = {k: v for k, v in template.dict().items() if v is not None}
        if updates:
            db.update_template(template_id, **updates)

        updated = db.get_template(template_id)
        return updated
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/templates/{template_id}", response_model=MessageResponse)
def delete_template(template_id: int):
    """Delete a project template by ID."""
    try:
        success = db.delete_template(template_id)
        if not success:
            raise HTTPException(status_code=404, detail=f"Template {template_id} not found")
        return MessageResponse(message=f"Template {template_id} deleted successfully")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# =========================
# Analytics Endpoints
# =========================

@app.get("/api/analytics", response_model=AnalyticsResponse)
def get_analytics():
    """Get analytics data for charts and dashboards."""
    try:
        data = db.get_analytics()
        return AnalyticsResponse(
            summary=AnalyticsSummary(**data['summary']),
            by_status=[AnalyticsChartItem(**item) for item in data['by_status']],
            by_language=[AnalyticsChartItem(**item) for item in data['by_language']],
            by_type=[AnalyticsChartItem(**item) for item in data['by_type']],
            activity_over_time=[AnalyticsChartItem(**item) for item in data['activity_over_time']],
            progress_distribution=[AnalyticsChartItem(**item) for item in data['progress_distribution']],
            by_tag=[AnalyticsChartItem(**item) for item in data['by_tag']],
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


def _compute_inferred_edges(projects: list) -> list[GraphEdge]:
    """
    Compute inferred edges based on shared attributes.

    Inferred relationship types:
    - same_language: Projects using the same primary language
    """
    edges = []
    seen_pairs = set()

    # Group projects by language
    by_language = {}
    for p in projects:
        lang = p.get('primary_language')
        if lang:
            if lang not in by_language:
                by_language[lang] = []
            by_language[lang].append(p['id'])

    # Create edges for same language
    for lang, project_ids in by_language.items():
        if len(project_ids) > 1:
            for i, pid1 in enumerate(project_ids):
                for pid2 in project_ids[i+1:]:
                    pair = tuple(sorted([pid1, pid2]))
                    if pair not in seen_pairs:
                        seen_pairs.add(pair)
                        edges.append(GraphEdge(
                            source=pid1,
                            target=pid2,
                            relationship_type='same_language',
                            is_inferred=True
                        ))

    return edges


# =========================
# Screenshot Endpoints
# =========================

ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}

# Marker file (one per project upload dir) holding the chosen cover filename.
# Its ".meta" suffix keeps it out of ALLOWED_IMAGE_EXTS so it never appears as
# a screenshot itself.
COVER_MARKER_NAME = "_cover.meta"


def _read_cover(project_dir: Path) -> Optional[str]:
    """Return the chosen cover filename for a project, if one is set and exists."""
    marker = project_dir / COVER_MARKER_NAME
    if not marker.is_file():
        return None
    filename = marker.read_text(encoding="utf-8").strip()
    if filename and (project_dir / filename).is_file():
        return filename
    return None


def _write_cover(project_dir: Path, filename: str) -> None:
    """Persist the chosen cover filename for a project."""
    (project_dir / COVER_MARKER_NAME).write_text(filename, encoding="utf-8")


def _clear_cover(project_dir: Path) -> None:
    """Remove the cover marker for a project, if present."""
    (project_dir / COVER_MARKER_NAME).unlink(missing_ok=True)


@app.get("/api/projects/{project_id}/screenshots", response_model=ScreenshotListResponse)
def list_screenshots(project_id: int):
    """List screenshots for a project, with the chosen cover sorted first."""
    project_dir = config.UPLOADS_DIR / str(project_id)
    if not project_dir.is_dir():
        return ScreenshotListResponse(screenshots=[], count=0)

    cover = _read_cover(project_dir)
    screenshots = []
    for path in sorted(project_dir.iterdir(), key=lambda p: p.name.lower()):
        if not path.is_file() or path.suffix.lower() not in ALLOWED_IMAGE_EXTS:
            continue
        label = path.stem.replace("_", " ").replace("-", " ").strip()
        screenshots.append(ScreenshotResponse(
            filename=path.name,
            url=f"/uploads/{project_id}/{path.name}",
            label=label,
            is_cover=path.name == cover,
        ))

    # Surface the cover first so consumers can treat screenshots[0] as the cover.
    screenshots.sort(key=lambda s: not s.is_cover)

    return ScreenshotListResponse(screenshots=screenshots, count=len(screenshots))


@app.put("/api/projects/{project_id}/screenshots/cover", response_model=MessageResponse)
def set_cover(project_id: int, payload: CoverRequest):
    """Choose which screenshot is used as the project's card cover."""
    project_dir = config.UPLOADS_DIR / str(project_id)
    filename = Path(payload.filename).name
    file_path = project_dir / filename

    if not file_path.resolve().is_relative_to(project_dir.resolve()):
        raise HTTPException(status_code=400, detail="Invalid filename")
    if file_path.suffix.lower() not in ALLOWED_IMAGE_EXTS or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Screenshot not found")

    _write_cover(project_dir, filename)
    return MessageResponse(message=f"Cover set to '{filename}'")


@app.delete("/api/projects/{project_id}/screenshots/cover", response_model=MessageResponse)
def clear_cover(project_id: int):
    """Clear the project's chosen cover, reverting to the default first screenshot."""
    project_dir = config.UPLOADS_DIR / str(project_id)
    if project_dir.is_dir():
        _clear_cover(project_dir)
    return MessageResponse(message="Cover cleared")


@app.post("/api/projects/{project_id}/screenshots", response_model=MessageResponse)
def upload_screenshot(project_id: int, file: UploadFile = File(...)):
    """Upload a screenshot for a project."""
    content_type = file.content_type or ""
    if not content_type.startswith("image/") or content_type == "image/svg+xml":
        raise HTTPException(status_code=400, detail="File must be a raster image")

    filename = Path(file.filename or "").name
    if not filename or Path(filename).suffix.lower() not in ALLOWED_IMAGE_EXTS:
        raise HTTPException(status_code=400, detail="Invalid image file type")

    project_dir = config.UPLOADS_DIR / str(project_id)
    project_dir.mkdir(parents=True, exist_ok=True)

    file_path = project_dir / filename
    if not file_path.resolve().is_relative_to(project_dir.resolve()):
        raise HTTPException(status_code=400, detail="Invalid filename")

    _CHUNK = 65536  # 64 KB
    written = 0
    try:
        with open(file_path, "wb") as buffer:
            while True:
                chunk = file.file.read(_CHUNK)
                if not chunk:
                    break
                written += len(chunk)
                if written > config.MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"Upload exceeds maximum allowed size of {config.MAX_UPLOAD_BYTES} bytes",
                    )
                buffer.write(chunk)
    except HTTPException:
        file_path.unlink(missing_ok=True)
        raise

    return MessageResponse(message=f"Screenshot '{filename}' uploaded successfully")


@app.delete("/api/projects/{project_id}/screenshots/{filename}", response_model=MessageResponse)
def delete_screenshot(project_id: int, filename: str):
    """Delete a screenshot for a project."""
    project_dir = config.UPLOADS_DIR / str(project_id)
    file_path = project_dir / filename

    if not file_path.resolve().is_relative_to(project_dir.resolve()):
        raise HTTPException(status_code=400, detail="Invalid filename")

    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Screenshot not found")

    file_path.unlink()
    # If the deleted file was the chosen cover, revert to the default.
    if _read_cover(project_dir) is None:
        _clear_cover(project_dir)
    return MessageResponse(message=f"Screenshot '{filename}' deleted")


# =========================
# Mermaid Diagram Endpoints
# =========================

def _sanitize_mermaid_label(text: str, max_length: int = 40) -> str:
    """Sanitize text so it is safe to embed inside a Mermaid label."""
    # Remove characters that break Mermaid syntax
    sanitized = text.replace('"', "'").replace('[', '(').replace(']', ')')
    sanitized = sanitized.replace('\n', ' ').replace('\r', ' ')
    if len(sanitized) > max_length:
        sanitized = sanitized[:max_length - 1] + '…'
    return sanitized


@app.get("/api/projects/{project_id}/mermaid", response_model=MermaidResponse)
def get_project_mermaid(project_id: int):
    """
    Return a Mermaid state diagram for a single project showing its lifecycle,
    current status, notes, and tags.
    """
    try:
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

        notes = db.list_notes(project_id)
        tags = db.list_project_tags(project_id)

        status = project.get('status', 'idea')
        name = _sanitize_mermaid_label(project.get('name', 'Project'), 50)

        lines = ['stateDiagram-v2']
        lines.append(f'    [*] --> idea : created')
        lines.append(f'    idea --> active : start work')
        lines.append(f'    active --> paused : pause')
        lines.append(f'    paused --> active : resume')
        lines.append(f'    active --> archived : complete/archive')
        lines.append(f'    paused --> archived : archive')
        lines.append(f'    idea --> archived : archive')
        lines.append('')

        # Annotate current status
        status_note = _sanitize_mermaid_label(name)
        lines.append(f'    note right of {status}')
        lines.append(f'        Current: {status_note}')

        if tags:
            tag_labels = [_sanitize_mermaid_label(t, 20) for t in tags[:5]]
            lines.append(f'        Tags: {", ".join(tag_labels)}')

        # Add the most recent note if available
        recent_notes = [n for n in notes if n.get('note_type') in ('log', 'reflection', 'blocker')]
        if recent_notes:
            last_note = recent_notes[-1]
            note_text = _sanitize_mermaid_label(last_note.get('content', ''), 50)
            note_type = last_note.get('note_type', 'log')
            lines.append(f'        Last {note_type}: {note_text}')

        lines.append(f'    end note')

        diagram = '\n'.join(lines)
        return MermaidResponse(diagram=diagram, diagram_type='stateDiagram-v2')

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/mermaid/overview", response_model=MermaidResponse)
def get_overview_mermaid():
    """
    Return a Mermaid mindmap diagram of all projects grouped by status.
    """
    try:
        all_projects = db.list_projects()

        by_status: Dict[str, List] = {'active': [], 'idea': [], 'paused': [], 'archived': []}
        for p in all_projects:
            s = p.get('status', 'idea')
            if s in by_status:
                by_status[s].append(p)

        lines = ['mindmap']
        lines.append('  root((ContextGrid))')

        status_icons = {
            'active': '🟢 Active',
            'idea': '💡 Ideas',
            'paused': '⏸ Paused',
            'archived': '📦 Archived',
        }

        for status_key in ('active', 'idea', 'paused', 'archived'):
            projects = by_status[status_key]
            if not projects:
                continue
            label = status_icons[status_key]
            lines.append(f'    {label}')
            for p in projects[:15]:  # cap per group to keep diagram readable
                p_name = _sanitize_mermaid_label(p.get('name', 'Unknown'), 35)
                lines.append(f'      {p_name}')

        diagram = '\n'.join(lines)
        return MermaidResponse(diagram=diagram, diagram_type='mindmap')

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# =========================
# README Snapshot Helpers
# =========================

# Timeout (in seconds) for fetching README content from GitHub raw URLs
_GITHUB_README_FETCH_TIMEOUT = 15.0


def _fetch_github_readme(
    owner: str, repo: str
) -> Tuple[Optional[str], Optional[str]]:
    """
    Fetch README.md content from a public GitHub repository.
    Tries 'main' and 'master' branches in order.

    Returns:
        (content, ref) if found, or (None, None) if not found
    """
    with httpx.Client(timeout=_GITHUB_README_FETCH_TIMEOUT) as client:
        for ref in ("main", "master"):
            url = f"https://raw.githubusercontent.com/{owner}/{repo}/{ref}/README.md"
            try:
                response = client.get(url)
                if response.status_code == 200:
                    return response.text, ref
            except httpx.RequestError:
                continue
    return None, None


# =========================
# GitHub Preview Endpoint
# =========================

@app.get("/api/github/preview", response_model=GitHubRepoPreview)
def github_preview(url: str = Query(..., min_length=1, max_length=500)):
    """
    Suggest project fields (name, description, language, stack, package
    manager) for a GitHub repository URL. Read-only: nothing is saved.
    """
    owner, repo = _parse_github_url(url)
    if not owner or not repo:
        raise HTTPException(
            status_code=400,
            detail="Not a GitHub repository URL. Use https://github.com/owner/repo "
            "or git@github.com:owner/repo.git.",
        )
    try:
        return fetch_repo_preview(owner, repo, config.GITHUB_TOKEN)
    except GitHubError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail)


@app.get("/api/github/repositories", response_model=GitHubRepositoryList)
async def github_repositories(response: Response) -> GitHubRepositoryList:
    """List repositories owned by the account authenticated by GITHUB_TOKEN."""
    response.headers["Cache-Control"] = "no-store"
    try:
        repositories = await fetch_owned_repositories(config.GITHUB_TOKEN)
    except GitHubError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.detail,
            headers={"Cache-Control": "no-store"},
        ) from None
    return GitHubRepositoryList(repositories=repositories)


# =========================
# README Snapshot Endpoints
# =========================

@app.get("/api/projects/{project_id}/readme", response_model=ReadmeSnapshotResponse)
def get_readme_snapshot(project_id: int):
    """Get the stored README snapshot for a project."""
    try:
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

        snapshot = db.get_readme_snapshot(project_id)
        if not snapshot:
            raise HTTPException(
                status_code=404,
                detail="No README snapshot attached to this project. Use the attach action to fetch one."
            )
        return ReadmeSnapshotResponse(
            project_id=snapshot['project_id'],
            content=snapshot['content'],
            source_ref=snapshot.get('source_ref'),
            fetched_at=snapshot['fetched_at'],
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/projects/{project_id}/readme/attach", response_model=ReadmeAttachResponse)
def attach_readme(project_id: int):
    """
    Fetch README.md from the project's GitHub repository and store a snapshot.
    Requires the project to have a valid GitHub repo_url set.
    """
    try:
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

        repo_url = project.get("repo_url")
        if not repo_url:
            raise HTTPException(
                status_code=400,
                detail="Project has no repository URL. Set a GitHub repo URL on the project first."
            )

        owner, repo = _parse_github_url(repo_url)
        if not owner or not repo:
            raise HTTPException(
                status_code=400,
                detail=f"Could not parse a GitHub URL from: {repo_url}"
            )

        content, ref = _fetch_github_readme(owner, repo)
        if content is None:
            raise HTTPException(
                status_code=404,
                detail=f"README.md not found in {owner}/{repo} (tried branches: main, master)"
            )

        if len(content.encode("utf-8")) > config.MAX_README_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"README exceeds maximum allowed size of {config.MAX_README_BYTES} bytes",
            )

        db.upsert_readme_snapshot(project_id, content, ref)
        snapshot = db.get_readme_snapshot(project_id)

        return ReadmeAttachResponse(
            message=f"README.md snapshot attached from {owner}/{repo} ({ref})",
            project_id=project_id,
            source_ref=ref,
            fetched_at=snapshot['fetched_at'],
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/projects/{project_id}/readme", response_model=MessageResponse)
def delete_readme_snapshot(project_id: int):
    """Delete the stored README snapshot for a project."""
    try:
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

        deleted = db.delete_readme_snapshot(project_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="No README snapshot found for this project")

        return MessageResponse(message=f"README snapshot for project {project_id} deleted")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# =========================
# React SPA serving (production)
# =========================
# If the React frontend has been built (frontend/dist/index.html exists),
# serve its assets and fall back to index.html for any non-/api route so
# client-side routing works on hard refresh. The Jinja UI at web/ is
# unaffected because it runs on a separate port.

_SPA_DIST = get_base_dir() / "frontend" / "dist"
_SPA_INDEX = _SPA_DIST / "index.html"

if _SPA_INDEX.exists():
    app.mount(
        "/assets",
        StaticFiles(directory=str(_SPA_DIST / "assets")),
        name="spa-assets",
    )

    @app.get("/favicon.svg", include_in_schema=False)
    def spa_favicon():
        path = _SPA_DIST / "favicon.svg"
        if path.exists():
            return FileResponse(str(path))
        raise HTTPException(status_code=404)

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str, request: Request):
        # API and reserved mounts should never hit this route.
        if (
            full_path.startswith("api/")
            or full_path.startswith("uploads/")
            or full_path.startswith("static/")
            or full_path.startswith("assets/")
            or full_path.startswith("docs")
            or full_path.startswith("openapi.json")
        ):
            raise HTTPException(status_code=404, detail="Not Found")
        return FileResponse(str(_SPA_INDEX))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        app,
        host=config.API_HOST,
        port=config.API_PORT,
        log_level="info"
    )
