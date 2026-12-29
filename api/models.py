"""
Pydantic models for API request/response validation.
These models define the structure of data exchanged via the API.
"""

from pydantic import BaseModel, Field, field_validator
from typing import List, Optional
from datetime import datetime
from urllib.parse import urlparse

from src.project_types import PROJECT_TYPE_PATTERN


def _validate_http_scheme(v: Optional[str]) -> Optional[str]:
    """Reject URLs with non-http(s) schemes (blocks javascript:, data:, file:, etc.)."""
    if v is None:
        return v
    if urlparse(v).scheme.lower() not in ("http", "https"):
        raise ValueError("URL must use http or https scheme")
    return v


# =========================
# Project Models
# =========================

class ProjectBase(BaseModel):
    """Base model for project data."""
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    status: str = Field(default="idea", pattern="^(idea|active|paused|archived)$")
    project_type: Optional[str] = Field(None, pattern=PROJECT_TYPE_PATTERN)
    primary_language: Optional[str] = None
    project_group: Optional[str] = Field(None, max_length=100)
    stack: Optional[str] = None
    repo_url: Optional[str] = None
    local_path: Optional[str] = None
    scope_size: Optional[str] = Field(None, pattern="^(tiny|medium|long-haul)?$")
    learning_goal: Optional[str] = None
    progress: int = Field(default=0, ge=0, le=100)
    folder_structure: Optional[str] = Field(None, max_length=65535)
    folder_structure_img_url: Optional[str] = Field(None, max_length=2000)
    package_manager: Optional[str] = Field(None, max_length=100)

    @field_validator("repo_url", "folder_structure_img_url")
    @classmethod
    def validate_http_urls(cls, v: Optional[str]) -> Optional[str]:
        return _validate_http_scheme(v)

    @field_validator("package_manager", "project_group")
    @classmethod
    def normalize_package_manager(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        stripped = v.strip()
        return stripped or None


class ProjectCreate(ProjectBase):
    """Model for creating a new project."""
    pass


class ProjectUpdate(BaseModel):
    """Model for updating a project. All fields are optional."""
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    status: Optional[str] = Field(None, pattern="^(idea|active|paused|archived)$")
    project_type: Optional[str] = Field(None, pattern=PROJECT_TYPE_PATTERN)
    primary_language: Optional[str] = None
    project_group: Optional[str] = Field(None, max_length=100)
    stack: Optional[str] = None
    repo_url: Optional[str] = None
    local_path: Optional[str] = None
    scope_size: Optional[str] = Field(None, pattern="^(tiny|medium|long-haul)?$")
    learning_goal: Optional[str] = None
    progress: Optional[int] = Field(None, ge=0, le=100)
    folder_structure: Optional[str] = Field(None, max_length=65535)
    folder_structure_img_url: Optional[str] = Field(None, max_length=2000)
    package_manager: Optional[str] = Field(None, max_length=100)

    @field_validator("repo_url", "folder_structure_img_url")
    @classmethod
    def validate_http_urls(cls, v: Optional[str]) -> Optional[str]:
        return _validate_http_scheme(v)

    @field_validator("package_manager", "project_group")
    @classmethod
    def normalize_package_manager(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        stripped = v.strip()
        return stripped or None


class ProjectResponse(ProjectBase):
    """Model for project response."""
    id: int
    created_at: str
    last_worked_at: Optional[str] = None
    is_archived: int = 0
    open_task_count: int = 0

    class Config:
        from_attributes = True


# =========================
# Note Models
# =========================

class NoteBase(BaseModel):
    """Base model for note data."""
    content: str = Field(..., min_length=1)
    note_type: str = Field(default="log", pattern="^(log|idea|blocker|reflection|future_idea)$")


class NoteCreate(NoteBase):
    """Model for creating a new note."""
    pass


class NoteResponse(NoteBase):
    """Model for note response."""
    id: int
    project_id: int
    created_at: str
    task_status: str = "active"

    class Config:
        from_attributes = True


class NoteStatusUpdate(BaseModel):
    """Model for updating only the task_status of a note."""
    status: str = Field(..., pattern="^(active|completed|archived)$")


# =========================
# Tag Models
# =========================

class TagBase(BaseModel):
    """Base model for tag data."""
    name: str = Field(..., min_length=1, max_length=100)


class TagCreate(TagBase):
    """Model for adding a tag to a project."""
    pass


class TagResponse(BaseModel):
    """Model for tag response."""
    name: str
    project_count: int = 0
    
    class Config:
        from_attributes = True


class TagSimple(BaseModel):
    """Simple tag model with just the name."""
    name: str


# =========================
# Response Models
# =========================

class HealthResponse(BaseModel):
    """Health check response."""
    status: str
    message: str


class MessageResponse(BaseModel):
    """Generic message response."""
    message: str


class TouchResponse(BaseModel):
    """Response for touch endpoint."""
    message: str
    last_worked_at: str


class ProjectListResponse(BaseModel):
    """Response for listing projects."""
    projects: list[ProjectResponse]
    total: int


class TagListResponse(BaseModel):
    """Response for listing tags."""
    tags: list[TagResponse]
    total: int


class NoteListResponse(BaseModel):
    """Response for listing notes."""
    notes: list[NoteResponse]
    total: int


class TaskNoteResponse(NoteBase):
    """Note response enriched with parent project info, for cross-project task listing."""
    id: int
    project_id: int
    created_at: str
    task_status: str = "active"
    project_name: str
    project_status: str

    class Config:
        from_attributes = True


class TaskListResponse(BaseModel):
    """Response for listing notes/tasks across all projects."""
    tasks: list[TaskNoteResponse]
    total: int


# =========================
# Relationship Models
# =========================

class RelationshipBase(BaseModel):
    """Base model for relationship data."""
    target_project_id: int
    relationship_type: str = Field(..., pattern="^(related_to|depends_on|part_of)$")


class RelationshipCreate(RelationshipBase):
    """Model for creating a new relationship."""
    pass


class RelationshipResponse(BaseModel):
    """Model for relationship response."""
    id: int
    source_project_id: int
    target_project_id: int
    relationship_type: str
    target_project_name: str
    direction: str = "outgoing"
    created_at: str

    class Config:
        from_attributes = True


class RelationshipListResponse(BaseModel):
    """Response for listing relationships."""
    relationships: list[RelationshipResponse]
    total: int


# =========================
# Graph Data Models
# =========================

# =========================
# Activity / Heatmap Models
# =========================

class ActivityDay(BaseModel):
    """A single day's activity data for the heatmap."""
    date: str
    count: int
    projects: str = ""


class ActivityStreakResponse(BaseModel):
    """Streak tracking data."""
    current_streak: int
    longest_streak: int


class ActivityHeatmapResponse(BaseModel):
    """Full heatmap response with activity data and streaks."""
    days: list[ActivityDay]
    streak: ActivityStreakResponse


class GraphNode(BaseModel):
    """Node in the project graph."""
    id: int
    label: str
    status: str
    project_type: Optional[str] = None
    primary_language: Optional[str] = None


class GraphEdge(BaseModel):
    """Edge in the project graph."""
    source: int
    target: int
    relationship_type: str
    is_inferred: bool = False


class GraphDataResponse(BaseModel):
    """Full graph data for visualization."""
    nodes: list[GraphNode]
    edges: list[GraphEdge]


# =========================
# Project Link Models
# =========================

class LinkBase(BaseModel):
    """Base model for project link data."""
    title: str = Field(..., min_length=1, max_length=255)
    url: str = Field(..., min_length=1, max_length=2000)
    link_type: str = Field(default="other", pattern="^(docs|deployment|design|board|repo|other)$")

    @field_validator("url")
    @classmethod
    def validate_url(cls, v: str) -> str:
        return _validate_http_scheme(v)


class LinkCreate(LinkBase):
    """Model for creating a new project link."""
    pass


class LinkResponse(LinkBase):
    """Model for project link response."""
    id: int
    project_id: int
    created_at: str

    class Config:
        from_attributes = True


class LinkListResponse(BaseModel):
    """Response for listing project links."""
    links: list[LinkResponse]
    total: int


# =========================
# Project Command Models
# =========================

class CommandBase(BaseModel):
    """Base model for project command data."""
    label: str = Field(..., min_length=1, max_length=255)
    command: str = Field(..., min_length=1)


class CommandCreate(CommandBase):
    """Model for creating a new project command."""
    pass


class CommandResponse(CommandBase):
    """Model for project command response."""
    id: int
    project_id: int
    created_at: str

    class Config:
        from_attributes = True


class CommandListResponse(BaseModel):
    """Response for listing project commands."""
    commands: list[CommandResponse]
    total: int


# =========================
# Project Package Models
# =========================

class PackageBase(BaseModel):
    """Base model for project package data."""
    name: str = Field(..., min_length=1, max_length=255)
    version: Optional[str] = Field(None, max_length=100)
    package_type: str = Field(default="prod", pattern="^(prod|dev|optional|peer|other)$")
    description: Optional[str] = None

    @field_validator("name")
    @classmethod
    def validate_non_empty_name(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped:
            raise ValueError("Package name cannot be empty")
        return stripped


class PackageCreate(PackageBase):
    """Model for creating a new project package."""
    pass


class PackageUpdate(BaseModel):
    """Model for updating a project package. All fields optional."""
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    version: Optional[str] = Field(None, max_length=100)
    package_type: Optional[str] = Field(None, pattern="^(prod|dev|optional|peer|other)$")
    description: Optional[str] = None

    @field_validator("name")
    @classmethod
    def validate_non_empty_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        stripped = v.strip()
        if not stripped:
            raise ValueError("Package name cannot be empty")
        return stripped


class PackageResponse(PackageBase):
    """Model for project package response."""
    id: int
    project_id: int
    created_at: str

    class Config:
        from_attributes = True


class PackageListResponse(BaseModel):
    """Response for listing project packages."""
    packages: list[PackageResponse]
    total: int


# =========================
# Project Task Models (checkable per-project tasks)
# =========================

class ProjectTaskBase(BaseModel):
    """Base model for a project task."""
    title: str = Field(..., min_length=1, max_length=500)


class ProjectTaskCreate(ProjectTaskBase):
    """Model for creating a new project task."""
    pass


class ProjectTaskResponse(ProjectTaskBase):
    """Model for project task response."""
    id: int
    project_id: int
    is_completed: int = 0
    created_at: str

    class Config:
        from_attributes = True


class ProjectTaskListResponse(BaseModel):
    """Response for listing project tasks."""
    tasks: list[ProjectTaskResponse]
    total: int


# =========================
# Project Template Models
# =========================

class TemplateBase(BaseModel):
    """Base model for project template data."""
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    default_status: str = Field(default="idea", pattern="^(idea|active|paused|archived)$")
    default_project_type: Optional[str] = Field(None, pattern=PROJECT_TYPE_PATTERN)
    default_primary_language: Optional[str] = None
    default_stack: Optional[str] = None
    default_scope_size: Optional[str] = Field(None, pattern="^(tiny|medium|long-haul)?$")
    default_learning_goal: Optional[str] = None
    default_tags: Optional[str] = None  # comma-separated


class TemplateCreate(TemplateBase):
    """Model for creating a new project template."""
    pass


class TemplateUpdate(BaseModel):
    """Model for updating a project template. All fields optional."""
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    default_status: Optional[str] = Field(None, pattern="^(idea|active|paused|archived)$")
    default_project_type: Optional[str] = Field(None, pattern=PROJECT_TYPE_PATTERN)
    default_primary_language: Optional[str] = None
    default_stack: Optional[str] = None
    default_scope_size: Optional[str] = Field(None, pattern="^(tiny|medium|long-haul)?$")
    default_learning_goal: Optional[str] = None
    default_tags: Optional[str] = None


class TemplateResponse(TemplateBase):
    """Model for project template response."""
    id: int
    created_at: str

    class Config:
        from_attributes = True


class TemplateListResponse(BaseModel):
    """Response for listing project templates."""
    templates: list[TemplateResponse]
    total: int


# =========================
# Analytics Models
# =========================

class AnalyticsChartItem(BaseModel):
    """A single data point for a chart."""
    label: str
    value: int


class AnalyticsSummary(BaseModel):
    """Summary statistics for the analytics dashboard."""
    total: int = 0
    active: int = 0
    ideas: int = 0
    paused: int = 0
    archived: int = 0
    avg_progress: float = 0.0


class AnalyticsResponse(BaseModel):
    """Full analytics response with all chart data."""
    summary: AnalyticsSummary
    by_status: list[AnalyticsChartItem]
    by_language: list[AnalyticsChartItem]
    by_type: list[AnalyticsChartItem]
    activity_over_time: list[AnalyticsChartItem]
    progress_distribution: list[AnalyticsChartItem]
    by_tag: list[AnalyticsChartItem]


# =========================
# Screenshot Models
# =========================

class ScreenshotResponse(BaseModel):
    """Model for a single screenshot."""
    filename: str
    url: str
    label: str
    is_cover: bool = False


class ScreenshotListResponse(BaseModel):
    """Model for list of screenshots."""
    screenshots: list[ScreenshotResponse]
    count: int


class CoverRequest(BaseModel):
    """Request body for selecting a project's cover screenshot."""
    filename: str


# =========================
# Mermaid Diagram Models
# =========================

class MermaidResponse(BaseModel):
    """Response containing a Mermaid diagram definition string."""
    diagram: str
    diagram_type: str


# =========================
# GitHub Preview Models
# =========================

class GitHubRepoPreview(BaseModel):
    """
    Suggested project fields derived from a GitHub repository.

    Returned by ``GET /api/github/preview``; nothing is saved. Every suggestion
    is optional — the form fills only fields that are currently empty.
    """
    owner: str
    repo: str
    repo_url: Optional[str] = None
    name: Optional[str] = None
    description: Optional[str] = None
    primary_language: Optional[str] = None
    stack: Optional[str] = None
    stack_source: Optional[str] = Field(None, pattern="^(manifests|topics|languages)$")
    package_manager: Optional[str] = None


class GitHubRepository(BaseModel):
    """An owned repository visible to the configured GitHub token."""
    id: int
    name: str
    html_url: str
    private: bool


class GitHubRepositoryList(BaseModel):
    """Complete, sorted list of repositories visible to the token."""
    repositories: List[GitHubRepository]


# =========================
# Sign-in Models
# =========================

class LoginRequest(BaseModel):
    """API token submitted from the sign-in screen."""
    token: str = Field(..., max_length=1000)


class SessionResponse(BaseModel):
    """Whether the server needs sign-in and whether the browser has a session."""
    auth_required: bool
    authenticated: bool


# =========================
# README Snapshot Models
# =========================

class ReadmeSnapshotResponse(BaseModel):
    """Model for a stored README snapshot."""
    project_id: int
    content: str
    source_ref: Optional[str] = None
    fetched_at: str

    class Config:
        from_attributes = True


class ReadmeAttachResponse(BaseModel):
    """Response after attaching/refreshing a README snapshot."""
    message: str
    project_id: int
    source_ref: Optional[str] = None
    fetched_at: str
