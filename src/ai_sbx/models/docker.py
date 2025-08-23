"""Docker-related data models."""

from __future__ import annotations

import re
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator


class DockerTargetType(str, Enum):
    """Types of Docker build targets."""

    BASE = "base"
    APPLICATION = "application"
    SERVICE = "service"
    VARIANT = "variant"


class BuildStatus(str, Enum):
    """Build status enumeration."""

    PENDING = "pending"
    BUILDING = "building"
    SUCCESS = "success"
    FAILED = "failed"
    SKIPPED = "skipped"


class DockerTarget(BaseModel):
    """Docker bake target configuration."""

    name: str = Field(..., description="Target name")
    context: Path = Field(..., description="Build context path")
    dockerfile: Path = Field(..., description="Dockerfile path")
    tags: list[str] = Field(default_factory=list, description="Image tags")
    platforms: list[str] = Field(
        default_factory=lambda: ["linux/amd64"], description="Target platforms"
    )
    args: dict[str, str] = Field(default_factory=dict, description="Build arguments")
    contexts: dict[str, str] = Field(
        default_factory=dict, description="Named build contexts"
    )
    cache_from: list[str] = Field(
        default_factory=list, description="Cache source references"
    )
    cache_to: list[str] = Field(
        default_factory=list, description="Cache destination references"
    )
    depends_on: list[str] = Field(
        default_factory=list, description="Target dependencies"
    )
    target_type: DockerTargetType = Field(
        default=DockerTargetType.APPLICATION, description="Type of build target"
    )

    @field_validator("context", "dockerfile")
    @classmethod
    def validate_paths(cls, v: Path) -> Path:
        """Validate that paths exist."""
        if not v.exists():
            raise ValueError(f"Path does not exist: {v}")
        return v

    @field_validator("tags")
    @classmethod
    def validate_tags(cls, v: list[str]) -> list[str]:
        """Validate Docker image tags."""

        tag_pattern = re.compile(
            r"^[a-z0-9]+([\._\-][a-z0-9]+)*"
            r"(/[a-z0-9]+([\._\-][a-z0-9]+)*)*"
            r"(:[a-z0-9]+([\._\-][a-z0-9]+)*)?$"
        )

        for tag in v:
            if not tag_pattern.match(tag.lower()):
                raise ValueError(f"Invalid Docker tag: {tag}")

        return v

    @field_validator("platforms")
    @classmethod
    def validate_platforms(cls, v: list[str]) -> list[str]:
        """Validate platform specifications."""
        valid_platforms = {
            "linux/amd64",
            "linux/arm64",
            "linux/arm/v7",
            "linux/arm/v6",
            "linux/386",
            "linux/ppc64le",
            "linux/s390x",
            "windows/amd64",
            "darwin/amd64",
            "darwin/arm64",
        }

        for platform in v:
            if platform not in valid_platforms:
                raise ValueError(f"Unsupported platform: {platform}")

        return v


class DockerGroup(BaseModel):
    """Docker bake group configuration."""

    name: str = Field(..., description="Group name")
    targets: list[str] = Field(..., description="Target names in group")
    description: str | None = Field(None, description="Group description")


class DockerBuildConfig(BaseModel):
    """Complete Docker build configuration for docker-bake.hcl."""

    variables: dict[str, Any] = Field(
        default_factory=dict, description="Global variables"
    )
    targets: dict[str, DockerTarget] = Field(
        default_factory=dict, description="Build targets"
    )
    groups: dict[str, DockerGroup] = Field(
        default_factory=dict, description="Target groups"
    )

    def add_target(self, target: DockerTarget) -> None:
        """Add a build target."""
        self.targets[target.name] = target

    def add_group(self, group: DockerGroup) -> None:
        """Add a target group."""
        self.groups[group.name] = group

    def get_build_order(self) -> list[list[str]]:
        """Get targets in dependency order for parallel building."""
        # Topological sort of dependencies
        visited = set()
        temp_visited = set()
        order = []

        def visit(target_name: str) -> None:
            if target_name in temp_visited:
                raise ValueError(
                    f"Circular dependency detected involving {target_name}"
                )
            if target_name in visited:
                return

            temp_visited.add(target_name)

            target = self.targets.get(target_name)
            if target:
                for dep in target.depends_on:
                    visit(dep)

            temp_visited.remove(target_name)
            visited.add(target_name)
            order.append(target_name)

        # Visit all targets
        for target_name in self.targets:
            if target_name not in visited:
                visit(target_name)

        # Group targets by dependency level for parallel execution
        levels = []
        remaining = set(order)

        while remaining:
            current_level = []
            ready = set()

            for target_name in remaining:
                target = self.targets[target_name]
                if all(dep not in remaining for dep in target.depends_on):
                    ready.add(target_name)
                    current_level.append(target_name)

            if not ready:
                # Should not happen if circular dependencies are detected
                raise ValueError("Unable to resolve dependencies")

            levels.append(current_level)
            remaining -= ready

        return levels


class BuildResult(BaseModel):
    """Result of a Docker build operation."""

    target_name: str = Field(..., description="Target name")
    status: BuildStatus = Field(..., description="Build status")
    duration_seconds: float = Field(default=0.0, description="Build duration")
    image_id: str | None = Field(None, description="Built image ID")
    error_message: str | None = Field(None, description="Error message if failed")
    build_logs: list[str] = Field(default_factory=list, description="Build log lines")

    @property
    def succeeded(self) -> bool:
        """Check if build succeeded."""
        return self.status == BuildStatus.SUCCESS

    @property
    def failed(self) -> bool:
        """Check if build failed."""
        return self.status == BuildStatus.FAILED


