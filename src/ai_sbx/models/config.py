"""Configuration models using Pydantic v2."""

from __future__ import annotations

import re
from enum import Enum
from pathlib import Path

from pydantic import BaseModel, Field, field_validator, model_validator


class IDEType(str, Enum):
    """Supported IDE types for project initialization."""

    VSCODE = "vscode"
    PYCHARM = "pycharm"
    RIDER = "rider"
    GOLAND = "goland"
    DEVCONTAINER = "devcontainer"


class NotificationLevel(str, Enum):
    """Notification urgency levels."""

    LOW = "low"
    NORMAL = "normal"
    CRITICAL = "critical"


class ProjectConfig(BaseModel):
    """Project configuration with validation."""

    project_name: str = Field(..., min_length=1, description="Project name")
    project_dir: Path = Field(..., description="Project directory path")
    compose_project_name: str = Field(..., description="Docker Compose project name")
    preferred_ide: IDEType = Field(default=IDEType.VSCODE, description="Preferred IDE")
    upstream_proxy: str | None = Field(
        default=None, description="Upstream proxy URL (http:// or socks5://)"
    )
    no_upstream: list[str] = Field(
        default_factory=list, description="Domains that bypass upstream proxy"
    )
    user_whitelist_domains: list[str] = Field(
        default_factory=list, description="Custom whitelisted domains"
    )
    additional_registries: list[str] = Field(
        default_factory=list, description="Additional Docker registries"
    )
    auto_initialize_worktree: bool = Field(
        default=True, description="Auto-initialize new worktrees"
    )
    worktree_template_path: Path | None = Field(
        default=None, description="Path to worktree template directory"
    )
    # Enhanced fields for new functionality
    is_git_worktree: bool = Field(default=False, description="Whether this is a git worktree")
    parent_repo_path: Path | None = Field(None, description="Parent repository path")
    docker_registry_proxy_enabled: bool = Field(default=False, description="Docker registry proxy enabled")
    group_permissions_configured: bool = Field(default=False, description="Group permissions configured")
    notification_enabled: bool = Field(default=True, description="Notifications enabled")
    auto_cleanup_containers: bool = Field(default=True, description="Auto cleanup containers on worktree removal")
    task_folder_template: str = Field(default="tasks/{branch}", description="Task folder template pattern")
    
    # New worktree configuration fields (can override global settings)
    worktrees_base_dir: Path | None = Field(
        default=None, description="Project-specific worktrees base directory (overrides global)"
    )
    worktree_branch_prefix: str | None = Field(
        default=None, description="Project-specific branch prefix (overrides global)"
    )
    worktree_dir_pattern: str | None = Field(
        default=None, description="Project-specific directory pattern (overrides global)"
    )

    @field_validator("compose_project_name")
    @classmethod
    def validate_compose_name(cls, v: str) -> str:
        """Docker Compose project names must be lowercase alphanumeric."""
        # Convert to valid compose project name
        sanitized = re.sub(r"[^a-z0-9]", "", v.lower())
        if not sanitized:
            raise ValueError("Compose project name cannot be empty after sanitization")
        return sanitized

    @field_validator("upstream_proxy")
    @classmethod
    def validate_proxy_url(cls, v: str | None) -> str | None:
        """Validate upstream proxy URL format."""
        if v is None:
            return v

        if not (
            v.startswith("http://")
            or v.startswith("https://")
            or v.startswith("socks5://")
        ):
            raise ValueError(
                "Proxy URL must start with http://, https://, or socks5://"
            )

        return v

    @field_validator("user_whitelist_domains", "no_upstream")
    @classmethod
    def validate_domain_list(cls, v: list[str]) -> list[str]:
        """Validate domain names in lists."""
        validated = []
        domain_pattern = re.compile(
            r"^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(\.[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*$"
        )

        for raw_domain in v:
            domain = raw_domain.strip()
            if domain and domain_pattern.match(domain):
                validated.append(domain)
            elif domain:
                raise ValueError(f"Invalid domain name: {domain}")

        return validated

    @field_validator("worktrees_base_dir")
    @classmethod
    def validate_project_worktrees_base_dir(cls, v: Path | None) -> Path | None:
        """Validate project-specific worktrees base directory."""
        if v is None:
            return v
        return v.expanduser().resolve()

    @field_validator("worktree_branch_prefix")
    @classmethod
    def validate_project_branch_prefix(cls, v: str | None) -> str | None:
        """Validate project-specific branch prefix."""
        if v is None:
            return v
        
        if not v:
            return ""
        
        # Ensure it ends with / if it's not empty
        if not v.endswith("/"):
            v = f"{v}/"
            
        # Validate characters allowed in git branch names
        invalid_chars = ["~", "^", ":", "\\", "*", "?", "[", " ", "\t", "\n"]
        if any(char in v for char in invalid_chars):
            raise ValueError(f"Branch prefix contains invalid characters: {v}")
            
        return v

    @field_validator("worktree_dir_pattern")
    @classmethod
    def validate_project_dir_pattern(cls, v: str | None) -> str | None:
        """Validate project-specific directory pattern."""
        if v is None:
            return v
            
        if "{repo_name}" not in v:
            raise ValueError("Directory pattern must contain {repo_name} placeholder")
        if "{branch_path}" not in v:
            raise ValueError("Directory pattern must contain {branch_path} placeholder")
        return v

    @model_validator(mode="after")
    def validate_paths(self) -> ProjectConfig:
        """Validate path relationships."""
        # Ensure project directory exists or can be created
        if not self.project_dir.exists():
            try:
                self.project_dir.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                raise ValueError(
                    f"Cannot create project directory {self.project_dir}: {e}"
                ) from e

        # Validate template path if provided
        if self.worktree_template_path is not None and not self.worktree_template_path.exists():
                raise ValueError(
                    f"Worktree template path does not exist: {self.worktree_template_path}"
                )

        return self


class NotificationConfig(BaseModel):
    """Notification system configuration."""

    enabled: bool = Field(default=True, description="Enable notifications")
    desktop_alerts: bool = Field(default=True, description="Show desktop alerts")
    urgency_mapping: dict[str, NotificationLevel] = Field(
        default_factory=lambda: {
            "error": NotificationLevel.CRITICAL,
            "clarification": NotificationLevel.CRITICAL,
            "blocked": NotificationLevel.CRITICAL,
            "approval": NotificationLevel.CRITICAL,
            "complete": NotificationLevel.LOW,
            "info": NotificationLevel.NORMAL,
        },
        description="Map notification types to urgency levels",
    )
    watch_interval: float = Field(
        default=1.0, ge=0.1, le=60.0, description="File watch interval in seconds"
    )
    notification_timeout: int = Field(
        default=5000,
        ge=1000,
        le=30000,
        description="Desktop notification timeout in milliseconds",
    )


class DockerImageConfig(BaseModel):
    """Docker image build configuration."""

    name: str = Field(..., description="Image name")
    dockerfile_path: Path = Field(..., description="Path to Dockerfile")
    context_path: Path = Field(..., description="Build context path")
    build_args: dict[str, str] = Field(
        default_factory=dict, description="Docker build arguments"
    )
    tags: list[str] = Field(default_factory=list, description="Image tags")
    depends_on: list[str] = Field(
        default_factory=list, description="Dependencies (other image names)"
    )
    platforms: list[str] = Field(
        default_factory=lambda: ["linux/amd64"], description="Target platforms"
    )
    cache_from: list[str] = Field(default_factory=list, description="Cache sources")
    cache_to: list[str] = Field(default_factory=list, description="Cache destinations")

    @field_validator("dockerfile_path", "context_path")
    @classmethod
    def validate_paths_exist(cls, v: Path) -> Path:
        """Validate that paths exist."""
        if not v.exists():
            raise ValueError(f"Path does not exist: {v}")
        return v

    @field_validator("tags")
    @classmethod
    def validate_tags(cls, v: list[str]) -> list[str]:
        """Validate Docker image tags."""
        tag_pattern = re.compile(
            r"^[a-z0-9]+([\._\-][a-z0-9]+)*(/[a-z0-9]+([\._\-][a-z0-9]+)*)*(:[a-z0-9]+([\._\-][a-z0-9]+)*)?$"
        )

        for tag in v:
            if not tag_pattern.match(tag.lower()):
                raise ValueError(f"Invalid Docker tag: {tag}")

        return v


class GlobalConfig(BaseModel):
    """Global system-wide configuration."""

    # Worktree configuration
    worktrees_base_dir: Path = Field(
        default_factory=lambda: Path.home() / ".ai-sandbox" / "worktrees",
        description="Base directory for storing worktrees"
    )
    worktree_branch_prefix: str = Field(
        default="ai-sbx/",
        description="Default prefix for worktree branches"
    )
    worktree_dir_pattern: str = Field(
        default="{repo_name}/{branch_path}",
        description="Pattern for worktree directory structure"
    )

    # System detection fields
    detected_os: str = Field(
        default="unknown",
        description="Detected operating system (Darwin, Linux, Windows)"
    )
    detected_arch: str = Field(
        default="unknown",
        description="Detected architecture (arm64, x86_64, etc)"
    )
    
    # Template configuration
    templates_dir: Path = Field(
        default_factory=lambda: Path.home() / ".ai-sandbox" / "templates",
        description="Directory containing Docker Compose templates"
    )
    templates_installed: bool = Field(
        default=False,
        description="Whether templates have been installed"
    )
    templates_version: str = Field(
        default="",
        description="Version of installed templates"
    )

    # General preferences
    preferred_ide: IDEType = Field(default=IDEType.VSCODE)
    notification: NotificationConfig = Field(default_factory=NotificationConfig)
    
    # Git configuration
    git_user_name: str | None = Field(default=None)
    git_user_email: str | None = Field(default=None)

    # Shell preferences
    shell_completions: bool = Field(default=True)
    colored_output: bool = Field(default=True)

    # Development preferences
    auto_lint: bool = Field(default=True)
    auto_format: bool = Field(default=True)
    pre_commit_hooks: bool = Field(default=True)

    @field_validator("worktrees_base_dir")
    @classmethod
    def validate_worktrees_base_dir(cls, v: Path) -> Path:
        """Validate and expand worktrees base directory."""
        expanded = v.expanduser().resolve()
        return expanded

    @field_validator("worktree_branch_prefix")
    @classmethod
    def validate_branch_prefix(cls, v: str) -> str:
        """Validate branch prefix format."""
        if not v:
            return ""
        
        # Ensure it ends with / if it's not empty
        if not v.endswith("/"):
            v = f"{v}/"
            
        # Validate characters allowed in git branch names
        invalid_chars = ["~", "^", ":", "\\", "*", "?", "[", " ", "\t", "\n"]
        if any(char in v for char in invalid_chars):
            raise ValueError(f"Branch prefix contains invalid characters: {v}")
            
        return v

    @field_validator("templates_dir")
    @classmethod
    def validate_templates_dir(cls, v: Path) -> Path:
        """Validate and expand templates directory."""
        expanded = v.expanduser().resolve()
        return expanded

    @field_validator("worktree_dir_pattern")
    @classmethod
    def validate_dir_pattern(cls, v: str) -> str:
        """Validate directory pattern contains required placeholders."""
        if "{repo_name}" not in v:
            raise ValueError("Directory pattern must contain {repo_name} placeholder")
        if "{branch_path}" not in v:
            raise ValueError("Directory pattern must contain {branch_path} placeholder")
        return v


class UserConfig(BaseModel):
    """User-specific configuration (from .user.env, config files, etc.)."""

    preferred_ide: IDEType = Field(default=IDEType.VSCODE)
    upstream_proxy: str | None = Field(default=None)
    no_upstream: list[str] = Field(default_factory=list)
    user_whitelist_domains: list[str] = Field(default_factory=list)
    notification: NotificationConfig = Field(default_factory=NotificationConfig)
    docker_registry: str | None = Field(default=None)
    docker_build_parallel: bool = Field(default=True)
    docker_cache_from: list[str] = Field(default_factory=list)

    # Git configuration
    git_user_name: str | None = Field(default=None)
    git_user_email: str | None = Field(default=None)

    # Shell preferences
    shell_completions: bool = Field(default=True)
    colored_output: bool = Field(default=True)

    # Development preferences
    auto_lint: bool = Field(default=True)
    auto_format: bool = Field(default=True)
    pre_commit_hooks: bool = Field(default=True)

    @field_validator("upstream_proxy")
    @classmethod
    def validate_proxy_url(cls, v: str | None) -> str | None:
        """Validate upstream proxy URL format."""
        if v is None:
            return v

        if not (
            v.startswith("http://")
            or v.startswith("https://")
            or v.startswith("socks5://")
        ):
            raise ValueError(
                "Proxy URL must start with http://, https://, or socks5://"
            )

        return v
