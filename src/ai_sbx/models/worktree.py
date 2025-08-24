"""Git worktree data models."""

from __future__ import annotations

import re
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator


class WorktreeStatus(str, Enum):
    """Git worktree status."""

    ACTIVE = "active"
    INACTIVE = "inactive"
    DETACHED = "detached"
    BARE = "bare"
    PRUNABLE = "prunable"


class WorktreeConfig(BaseModel):
    """Git worktree configuration and metadata."""

    name: str = Field(..., description="Worktree name")
    path: Path = Field(..., description="Worktree directory path")
    branch: str = Field(..., description="Git branch name")
    description: str | None = Field(None, description="User description")
    created_at: datetime = Field(
        default_factory=datetime.now, description="Creation timestamp"
    )
    last_modified: datetime = Field(
        default_factory=datetime.now, description="Last modification timestamp"
    )
    status: WorktreeStatus = Field(
        default=WorktreeStatus.ACTIVE, description="Worktree status"
    )
    commit_hash: str | None = Field(None, description="Current commit hash")
    is_clean: bool = Field(
        default=True, description="Whether working directory is clean"
    )
    unpushed_commits: int = Field(
        default=0, ge=0, description="Number of unpushed commits"
    )
    uncommitted_changes: int = Field(
        default=0, ge=0, description="Number of uncommitted changes"
    )
    # Enhanced fields for new functionality
    task_folder: Path | None = Field(None, description="Path to task folder")
    requirements_file: Path | None = Field(None, description="Path to requirements file")
    has_devcontainer: bool = Field(default=False, description="Has DevContainer configuration")
    has_docker_compose: bool = Field(default=False, description="Has Docker Compose configuration")
    docker_services: list[str] = Field(default_factory=list, description="Docker Compose services")
    containers_running: bool = Field(default=False, description="Whether Docker containers are running")
    preferred_ide: str | None = Field(None, description="Preferred IDE for this worktree")
    tags: list[str] = Field(default_factory=list, description="User-defined tags")
    
    # New fields for enhanced functionality
    repo_name: str | None = Field(None, description="Repository name (extracted from path or git remote)")
    branch_without_prefix: str | None = Field(None, description="Branch name without prefix (e.g., feat/new-ui)")
    worktree_config_version: str = Field(default="v2", description="Configuration version for migration compatibility")

    @field_validator("branch")
    @classmethod
    def validate_branch_name(cls, v: str) -> str:
        """Validate git branch name format."""
        # Basic git branch name validation
        if not v or v.startswith("-") or v.endswith(".") or ".." in v:
            raise ValueError(f"Invalid branch name: {v}")

        # Check for invalid characters
        invalid_chars = ["~", "^", ":", "\\", "*", "?", "[", " ", "\t", "\n"]
        if any(char in v for char in invalid_chars):
            raise ValueError(f"Branch name contains invalid characters: {v}")

        return v

    @field_validator("commit_hash")
    @classmethod
    def validate_commit_hash(cls, v: str | None) -> str | None:
        """Validate git commit hash format."""
        if v is None:
            return v

        # Git commit hashes are 40 character hexadecimal strings (SHA-1)
        # or 64 character hexadecimal strings (SHA-256)
        if len(v) not in [40, 64] or not all(
            c in "0123456789abcdef" for c in v.lower()
        ):
            raise ValueError(f"Invalid commit hash: {v}")

        return v.lower()

    @property
    def is_active(self) -> bool:
        """Check if worktree is currently active."""
        return self.status == WorktreeStatus.ACTIVE

    @property
    def has_changes(self) -> bool:
        """Check if worktree has uncommitted or unpushed changes."""
        return self.uncommitted_changes > 0 or self.unpushed_commits > 0

    @property
    def display_name(self) -> str:
        """Get display name for UI."""
        if self.description:
            return f"{self.name} - {self.description}"
        return self.name

    @property
    def age_days(self) -> int:
        """Get age of worktree in days."""
        return (datetime.now() - self.created_at).days

    def update_status(
        self,
        status: WorktreeStatus | None = None,
        is_clean: bool | None = None,
        commit_hash: str | None = None,
        unpushed_commits: int | None = None,
        uncommitted_changes: int | None = None,
    ) -> None:
        """Update worktree status information."""
        if status is not None:
            self.status = status
        if is_clean is not None:
            self.is_clean = is_clean
        if commit_hash is not None:
            self.commit_hash = commit_hash
        if unpushed_commits is not None:
            self.unpushed_commits = unpushed_commits
        if uncommitted_changes is not None:
            self.uncommitted_changes = uncommitted_changes

        self.last_modified = datetime.now()

    def get_task_description(self) -> str | None:
        """Get task description from requirements file."""
        if not self.requirements_file or not self.requirements_file.exists():
            return None
            
        try:
            content = self.requirements_file.read_text()
            first_line = content.split("\n")[0]
            if first_line.startswith("# Task: "):
                return first_line[8:].strip()
        except Exception:
            pass
        
        return None

    def update_docker_info(self, docker_info: dict[str, Any]) -> None:
        """Update Docker-related information."""
        self.has_devcontainer = docker_info.get("has_devcontainer", False)
        self.has_docker_compose = docker_info.get("has_docker_compose", False)
        self.docker_services = docker_info.get("compose_services", [])
        self.containers_running = docker_info.get("containers_running", False)
        self.update_last_modified()

    def add_tag(self, tag: str) -> None:
        """Add a tag to the worktree."""
        if tag and tag not in self.tags:
            self.tags.append(tag)
            self.update_last_modified()

    def remove_tag(self, tag: str) -> bool:
        """Remove a tag from the worktree. Returns True if removed."""
        if tag in self.tags:
            self.tags.remove(tag)
            self.update_last_modified()
            return True
        return False

    def has_tag(self, tag: str) -> bool:
        """Check if worktree has a specific tag."""
        return tag in self.tags

    @property
    def docker_status(self) -> str:
        """Get Docker status description."""
        if not self.has_docker_compose and not self.has_devcontainer:
            return "No Docker"
        
        status_parts = []
        if self.has_devcontainer:
            status_parts.append("DevContainer")
        if self.has_docker_compose:
            service_count = len(self.docker_services)
            if service_count > 0:
                status_parts.append(f"Compose ({service_count} services)")
            else:
                status_parts.append("Compose")
                
        if self.containers_running:
            status_parts.append("Running")
        
        return " + ".join(status_parts)

    @property
    def task_status(self) -> str:
        """Get task status description."""
        if self.task_folder and self.task_folder.exists():
            return "Has task folder"
        return "No task folder"

    def update_last_modified(self) -> None:
        """Update the last modified timestamp."""
        self.last_modified = datetime.now()


class WorktreeCreateRequest(BaseModel):
    """Request model for creating a new worktree."""

    description: str = Field(..., min_length=1, description="Task description")
    branch_name: str | None = Field(None, description="Custom branch name")
    base_branch: str = Field(default="main", description="Base branch to branch from")
    auto_initialize: bool = Field(default=True, description="Auto-initialize worktree")
    template_path: Path | None = Field(None, description="Template directory path")
    
    # New fields for enhanced functionality
    branch_prefix: str | None = Field(None, description="Branch prefix to use (overrides config)")
    use_new_path_strategy: bool = Field(default=True, description="Use new worktree path generation strategy")

    @field_validator("branch_name")
    @classmethod
    def validate_branch_name(cls, v: str | None) -> str | None:
        """Validate custom branch name if provided."""
        if v is None:
            return v

        # Same validation as WorktreeConfig.branch
        if not v or v.startswith("-") or v.endswith(".") or ".." in v:
            raise ValueError(f"Invalid branch name: {v}")

        invalid_chars = ["~", "^", ":", "\\", "*", "?", "[", " ", "\t", "\n"]
        if any(char in v for char in invalid_chars):
            raise ValueError(f"Branch name contains invalid characters: {v}")

        return v

    def generate_branch_name(self, prefix: str = "ai-sbx/") -> str:
        """Generate a branch name from the description with optional prefix."""
        if self.branch_name:
            # If custom branch name provided, add prefix if not already present
            full_name = self.branch_name
            if prefix and not full_name.startswith(prefix):
                full_name = f"{prefix}{full_name}"
            return full_name

        # Convert description to valid branch name
        # Replace spaces and special chars with hyphens
        name = re.sub(r"[^\w\s-]", "", self.description.lower())
        name = re.sub(r"[-\s]+", "-", name)
        name = name.strip("-")

        # Limit length and ensure it starts with a letter/number
        name = name[:50]
        if not name or not name[0].isalnum():
            name = f"task-{name}" if name else "task"

        # Add prefix if provided
        if prefix:
            return f"{prefix}{name}"
        
        return name

    def generate_branch_name_without_prefix(self) -> str:
        """Generate branch name without any prefix."""
        return self.generate_branch_name(prefix="")

    def generate_worktree_name(self, prefix: str = "ai-sbx/") -> str:
        """Generate a worktree directory name (legacy method for compatibility)."""
        branch_name = self.generate_branch_name(prefix)
        # Remove prefix for directory name
        if prefix and branch_name.startswith(prefix):
            clean_name = branch_name[len(prefix):]
        else:
            clean_name = branch_name
        return f"worktree-{clean_name}"
