"""Notification data models for host communication."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class NotificationLevel(str, Enum):
    """Notification urgency levels."""

    CRITICAL = "critical"
    NORMAL = "normal"
    LOW = "low"


class NotificationType(str, Enum):
    """Types of notifications."""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"
    SUCCESS = "success"
    TASK_COMPLETE = "task_complete"
    CLARIFICATION = "clarification"
    BLOCKED = "blocked"
    APPROVAL = "approval"


class NotificationMessage(BaseModel):
    """A notification message to be sent to the host."""

    id: str = Field(..., description="Unique notification identifier")
    title: str = Field(..., min_length=1, description="Notification title")
    message: str = Field(..., min_length=1, description="Notification content")
    level: NotificationLevel = Field(
        default=NotificationLevel.NORMAL, description="Notification urgency level"
    )
    type: NotificationType = Field(
        default=NotificationType.INFO, description="Notification type"
    )
    timestamp: datetime = Field(
        default_factory=datetime.now, description="When notification was created"
    )
    source: str = Field(default="ai-sbx", description="Source component")
    metadata: dict[str, Any] = Field(
        default_factory=dict, description="Additional metadata"
    )
    expires_at: datetime | None = Field(
        None, description="When notification expires"
    )

    def to_file_content(self) -> str:
        """Convert notification to file content format."""
        content_lines = [
            f"ID={self.id}",
            f"TITLE={self.title}",
            f"MESSAGE={self.message}",
            f"LEVEL={self.level.value}",
            f"TYPE={self.type.value}",
            f"TIMESTAMP={self.timestamp.isoformat()}",
            f"SOURCE={self.source}",
        ]

        if self.expires_at:
            content_lines.append(f"EXPIRES_AT={self.expires_at.isoformat()}")

        if self.metadata:
            for key, value in self.metadata.items():
                content_lines.append(f"META_{key.upper()}={value}")

        return "\n".join(content_lines) + "\n"

    @classmethod
    def from_file_content(cls, content: str) -> NotificationMessage:
        """Create notification from file content."""
        lines = content.strip().split("\n")
        data = {}
        metadata = {}

        for line in lines:
            if "=" not in line:
                continue

            key, value = line.split("=", 1)

            if key.startswith("META_"):
                metadata_key = key[5:].lower()
                metadata[metadata_key] = value
            elif key == "TIMESTAMP":
                data["timestamp"] = datetime.fromisoformat(value)
            elif key == "EXPIRES_AT":
                data["expires_at"] = datetime.fromisoformat(value)
            elif key == "LEVEL":
                data["level"] = NotificationLevel(value)
            elif key == "TYPE":
                data["type"] = NotificationType(value)
            else:
                data[key.lower()] = value

        if metadata:
            data["metadata"] = metadata

        return cls(**data)

    def is_expired(self) -> bool:
        """Check if notification has expired."""
        if self.expires_at is None:
            return False
        return datetime.now() > self.expires_at


class NotificationWatchConfig(BaseModel):
    """Configuration for notification watching."""

    watch_directory: str = Field(
        ..., description="Directory to watch for notification files"
    )
    interval: float = Field(
        default=1.0, ge=0.1, le=60.0, description="Watch interval in seconds"
    )
    max_notifications: int = Field(
        default=100, ge=1, description="Maximum notifications to keep in memory"
    )
    cleanup_expired: bool = Field(
        default=True, description="Automatically cleanup expired notifications"
    )
    desktop_notifications: bool = Field(
        default=True, description="Show desktop notifications"
    )

    def get_watch_path(self) -> str:
        """Get the watch directory path, expanding user paths."""
        import os

        return os.path.expanduser(self.watch_directory)


class NotificationStats(BaseModel):
    """Statistics about notification processing."""

    total_processed: int = Field(default=0, description="Total notifications processed")
    by_level: dict[NotificationLevel, int] = Field(
        default_factory=dict, description="Count by notification level"
    )
    by_type: dict[NotificationType, int] = Field(
        default_factory=dict, description="Count by notification type"
    )
    last_processed: datetime | None = Field(
        None, description="When last notification was processed"
    )
    errors: int = Field(default=0, description="Number of processing errors")

    def increment(self, notification: NotificationMessage) -> None:
        """Increment counters for a processed notification."""
        self.total_processed += 1
        
        # Increment level counter
        if notification.level not in self.by_level:
            self.by_level[notification.level] = 0
        self.by_level[notification.level] += 1
        
        # Increment type counter  
        if notification.type not in self.by_type:
            self.by_type[notification.type] = 0
        self.by_type[notification.type] += 1
        
        self.last_processed = datetime.now()

    def increment_error(self) -> None:
        """Increment error counter."""
        self.errors += 1