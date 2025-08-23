"""Custom exceptions for ai-sbx CLI."""

from __future__ import annotations

from typing import Any


class AISbxError(Exception):
    """Base exception for ai-sbx CLI."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def __str__(self) -> str:
        return self.message


class ConfigurationError(AISbxError):
    """Configuration validation and loading errors."""

    def __init__(
        self,
        message: str,
        config_file: str | None = None,
        field: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, details)
        self.config_file = config_file
        self.field = field


class WorktreeError(AISbxError):
    """Git worktree related errors."""

    def __init__(
        self,
        message: str,
        worktree_name: str | None = None,
        branch_name: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, details)
        self.worktree_name = worktree_name
        self.branch_name = branch_name


class DockerError(AISbxError):
    """Docker related errors."""

    def __init__(
        self,
        message: str,
        image_name: str | None = None,
        container_name: str | None = None,
        exit_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, details)
        self.image_name = image_name
        self.container_name = container_name
        self.exit_code = exit_code


class SystemError(AISbxError):
    """System operation errors."""

    def __init__(
        self,
        message: str,
        command: str | None = None,
        exit_code: int | None = None,
        stdout: str | None = None,
        stderr: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, details)
        self.command = command
        self.exit_code = exit_code
        self.stdout = stdout
        self.stderr = stderr


class IDEError(AISbxError):
    """IDE detection and launching errors."""

    def __init__(
        self,
        message: str,
        ide_type: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, details)
        self.ide_type = ide_type


class NotificationError(AISbxError):
    """Notification system errors."""

    def __init__(
        self,
        message: str,
        notification_type: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, details)
        self.notification_type = notification_type


class ProjectInitError(AISbxError):
    """Project initialization errors."""

    def __init__(
        self,
        message: str,
        project_path: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, details)
        self.project_path = project_path
