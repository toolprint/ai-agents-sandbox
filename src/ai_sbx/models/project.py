"""Project configuration and initialization models."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator


class ProjectConfig(BaseModel):
    """Project configuration and metadata."""

    name: str = Field(..., min_length=1, description="Project name")
    path: Path = Field(..., description="Project root path")
    created_at: datetime = Field(
        default_factory=datetime.now, description="Project creation timestamp"
    )
    last_modified: datetime = Field(
        default_factory=datetime.now, description="Last modification timestamp"
    )
    environment: dict[str, str] = Field(
        default_factory=dict, description="Environment variables"
    )
    is_git_worktree: bool = Field(
        default=False, description="Whether project is a git worktree"
    )
    parent_repo: Path | None = Field(
        None, description="Parent repository path if this is a worktree"
    )
    docker_registry_proxy_enabled: bool = Field(
        default=False, description="Whether docker registry proxy is enabled"
    )
    group_permissions_configured: bool = Field(
        default=False, description="Whether group permissions are configured"
    )

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        """Validate project name format."""
        if not v or v.strip() != v:
            raise ValueError("Project name cannot be empty or have leading/trailing spaces")
        
        # Check for invalid characters in project names
        invalid_chars = ["<", ">", ":", '"', "|", "?", "*", "/", "\\"]
        if any(char in v for char in invalid_chars):
            raise ValueError(f"Project name contains invalid characters: {v}")
            
        return v

    @property
    def compose_project_name(self) -> str:
        """Get Docker Compose project name."""
        return self.name.lower().replace(" ", "-").replace("_", "-")

    @property
    def devcontainer_path(self) -> Path:
        """Get .devcontainer directory path."""
        return self.path / ".devcontainer"

    @property
    def env_file_path(self) -> Path:
        """Get .env file path."""
        return self.devcontainer_path / ".env"

    @property
    def user_env_file_path(self) -> Path:
        """Get .user.env file path (gitignored user preferences)."""
        return self.devcontainer_path / ".user.env"

    def update_last_modified(self) -> None:
        """Update the last modified timestamp."""
        self.last_modified = datetime.now()

    def add_environment_variable(self, key: str, value: str) -> None:
        """Add or update an environment variable."""
        self.environment[key] = value
        self.update_last_modified()

    def remove_environment_variable(self, key: str) -> bool:
        """Remove an environment variable. Returns True if removed."""
        if key in self.environment:
            del self.environment[key]
            self.update_last_modified()
            return True
        return False


class ProjectInitRequest(BaseModel):
    """Request model for initializing a project."""

    path: Path | None = Field(None, description="Project path (default: current directory)")
    force: bool = Field(default=False, description="Force overwrite existing configuration")
    skip_docker_proxy: bool = Field(
        default=False, description="Skip docker registry proxy setup"
    )
    skip_groups: bool = Field(
        default=False, description="Skip group permission configuration"
    )
    skip_tools: bool = Field(default=False, description="Skip tool installation")
    custom_project_name: str | None = Field(
        None, description="Custom project name override"
    )

    def get_project_path(self) -> Path:
        """Get the resolved project path."""
        if self.path is None:
            return Path.cwd()
        return self.path.resolve()


class GroupConfig(BaseModel):
    """Group permission configuration."""

    group_name: str = Field(default="local-ai-team", description="Group name")
    group_id: int = Field(default=3000, description="Group ID (GID)")
    user_ids: list[int] = Field(
        default_factory=list, description="User IDs to add to group"
    )
    directories: list[Path] = Field(
        default_factory=list, description="Directories to apply group permissions"
    )

    @field_validator("group_name")
    @classmethod
    def validate_group_name(cls, v: str) -> str:
        """Validate group name format."""
        if not v or not v.replace("-", "").replace("_", "").isalnum():
            raise ValueError("Group name must contain only alphanumeric, dash, and underscore characters")
        return v

    @field_validator("group_id")
    @classmethod
    def validate_group_id(cls, v: int) -> int:
        """Validate group ID range."""
        if not 1000 <= v <= 65534:
            raise ValueError("Group ID must be between 1000 and 65534")
        return v


class ToolRequirement(BaseModel):
    """Required tool specification."""

    name: str = Field(..., description="Tool name")
    command: str = Field(..., description="Command to check if tool exists")
    install_instructions: str | None = Field(
        None, description="Installation instructions"
    )
    required: bool = Field(default=True, description="Whether tool is required")
    version_command: str | None = Field(None, description="Command to check version")
    minimum_version: str | None = Field(None, description="Minimum required version")

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        """Validate tool name."""
        if not v or not v.strip():
            raise ValueError("Tool name cannot be empty")
        return v.strip()


class ProjectInitResults(BaseModel):
    """Results from project initialization."""

    project: ProjectConfig = Field(..., description="Initialized project configuration")
    created_files: list[Path] = Field(
        default_factory=list, description="Files created during initialization"
    )
    modified_files: list[Path] = Field(
        default_factory=list, description="Files modified during initialization"
    )
    errors: list[str] = Field(
        default_factory=list, description="Errors encountered during initialization"
    )
    warnings: list[str] = Field(
        default_factory=list, description="Warnings from initialization"
    )
    tools_checked: list[dict[str, Any]] = Field(
        default_factory=list, description="Results of tool availability checks"
    )
    docker_proxy_started: bool = Field(
        default=False, description="Whether docker registry proxy was started"
    )
    groups_configured: bool = Field(
        default=False, description="Whether group permissions were configured"
    )

    @property
    def has_errors(self) -> bool:
        """Check if initialization had any errors."""
        return len(self.errors) > 0

    @property
    def has_warnings(self) -> bool:
        """Check if initialization had any warnings."""
        return len(self.warnings) > 0

    @property
    def success(self) -> bool:
        """Check if initialization was successful (no errors)."""
        return not self.has_errors

    def add_error(self, error: str) -> None:
        """Add an error message."""
        self.errors.append(error)

    def add_warning(self, warning: str) -> None:
        """Add a warning message."""
        self.warnings.append(warning)

    def add_created_file(self, file_path: Path) -> None:
        """Add a created file."""
        self.created_files.append(file_path)

    def add_modified_file(self, file_path: Path) -> None:
        """Add a modified file."""
        self.modified_files.append(file_path)