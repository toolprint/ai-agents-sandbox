"""Notification service for host communication using watchfiles."""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import tempfile
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, AsyncGenerator, Callable

from watchfiles import Change, awatch

from ..exceptions import AISbxError
from ..models.notification import (
    NotificationLevel,
    NotificationMessage,
    NotificationStats,
    NotificationType,
    NotificationWatchConfig,
)

logger = logging.getLogger(__name__)


class NotificationError(AISbxError):
    """Notification-related errors."""

    def __init__(
        self, 
        message: str,
        notification_id: str | None = None,
        **details: Any
    ):
        super().__init__(message, **details)
        self.notification_id = notification_id


class NotificationService:
    """Service for handling notifications between container and host."""

    def __init__(self, config: NotificationWatchConfig | None = None):
        """Initialize notification service."""
        self.config = config or NotificationWatchConfig(
            watch_directory="~/.ai_agents_sandbox/notifications"
        )
        self.stats = NotificationStats()
        self._notification_handlers: list[Callable[[NotificationMessage], None]] = []
        self._cleanup_handlers: list[Callable[[], None]] = []
        self._running = False
        self._watch_task: asyncio.Task | None = None

    @property
    def watch_path(self) -> Path:
        """Get the notification watch directory path."""
        return Path(self.config.get_watch_path())

    def add_notification_handler(
        self, handler: Callable[[NotificationMessage], None]
    ) -> None:
        """Add a notification handler function."""
        self._notification_handlers.append(handler)

    def remove_notification_handler(
        self, handler: Callable[[NotificationMessage], None]
    ) -> bool:
        """Remove a notification handler. Returns True if removed."""
        if handler in self._notification_handlers:
            self._notification_handlers.remove(handler)
            return True
        return False

    def add_cleanup_handler(self, handler: Callable[[], None]) -> None:
        """Add a cleanup handler function."""
        self._cleanup_handlers.append(handler)

    async def ensure_watch_directory(self) -> None:
        """Ensure the watch directory exists."""
        try:
            watch_dir = self.watch_path
            watch_dir.mkdir(parents=True, exist_ok=True)
            
            # Ensure directory is writable
            test_file = watch_dir / f".test_{uuid.uuid4().hex[:8]}"
            try:
                test_file.write_text("test")
                test_file.unlink()
            except (PermissionError, OSError) as e:
                raise NotificationError(
                    f"Watch directory is not writable: {watch_dir}",
                    details={"path": str(watch_dir), "error": str(e)}
                ) from e
                
            logger.debug(f"Notification watch directory ready: {watch_dir}")
            
        except Exception as e:
            raise NotificationError(
                f"Failed to setup watch directory: {e}",
                details={"path": str(self.watch_path)}
            ) from e

    async def send_notification(
        self,
        title: str,
        message: str,
        level: NotificationLevel = NotificationLevel.NORMAL,
        notification_type: NotificationType = NotificationType.INFO,
        expires_at: datetime | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        """Send a notification to the host."""
        # Create notification
        notification_id = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
        
        notification = NotificationMessage(
            id=notification_id,
            title=title,
            message=message,
            level=level,
            type=notification_type,
            expires_at=expires_at,
            metadata=metadata or {},
        )

        await self.ensure_watch_directory()

        # Write notification to file
        notification_file = self.watch_path / f"{notification_id}.notification"
        
        try:
            # Use atomic write to prevent race conditions
            with tempfile.NamedTemporaryFile(
                mode='w',
                dir=self.watch_path,
                prefix='tmp_',
                suffix='.notification',
                delete=False,
                encoding='utf-8'
            ) as temp_file:
                temp_file.write(notification.to_file_content())
                temp_file.flush()
                temp_path = Path(temp_file.name)
            
            # Atomic move to final location
            temp_path.rename(notification_file)
            
            logger.info(f"Sent notification: {title} (ID: {notification_id})")
            logger.debug(f"Notification file: {notification_file}")
            
            return notification_id
            
        except Exception as e:
            # Cleanup temp file if it exists
            temp_path = Path(temp_file.name) if 'temp_file' in locals() else None
            if temp_path and temp_path.exists():
                temp_path.unlink(missing_ok=True)
                
            raise NotificationError(
                f"Failed to send notification: {e}",
                notification_id=notification_id,
                details={"title": title, "error": str(e)}
            ) from e

    async def send_quick_notification(
        self,
        title: str,
        message: str,
        level: NotificationLevel = NotificationLevel.NORMAL,
    ) -> str:
        """Send a quick notification with default settings."""
        return await self.send_notification(
            title=title,
            message=message,
            level=level,
            notification_type=NotificationType.INFO,
        )

    async def send_error_notification(
        self, title: str, message: str, metadata: dict[str, Any] | None = None
    ) -> str:
        """Send an error notification."""
        return await self.send_notification(
            title=title,
            message=message,
            level=NotificationLevel.CRITICAL,
            notification_type=NotificationType.ERROR,
            metadata=metadata,
        )

    async def send_task_complete_notification(
        self, task: str, details: str | None = None
    ) -> str:
        """Send a task completion notification."""
        message = f"Task completed: {task}"
        if details:
            message += f"\n\nDetails:\n{details}"
            
        return await self.send_notification(
            title="Task Complete",
            message=message,
            level=NotificationLevel.LOW,
            notification_type=NotificationType.TASK_COMPLETE,
            metadata={"task": task},
        )

    async def cleanup_expired_notifications(self) -> int:
        """Clean up expired notification files. Returns count of cleaned files."""
        if not self.config.cleanup_expired:
            return 0

        await self.ensure_watch_directory()
        cleaned_count = 0

        try:
            for notification_file in self.watch_path.glob("*.notification"):
                try:
                    content = notification_file.read_text(encoding='utf-8')
                    notification = NotificationMessage.from_file_content(content)
                    
                    if notification.is_expired():
                        notification_file.unlink()
                        cleaned_count += 1
                        logger.debug(f"Cleaned expired notification: {notification.id}")
                        
                except Exception as e:
                    logger.warning(f"Failed to process notification file {notification_file}: {e}")
                    
        except Exception as e:
            logger.error(f"Failed to cleanup expired notifications: {e}")

        if cleaned_count > 0:
            logger.info(f"Cleaned up {cleaned_count} expired notifications")

        return cleaned_count

    async def start_watching(self) -> None:
        """Start watching for notifications from the container."""
        if self._running:
            raise NotificationError("Notification watching is already running")

        await self.ensure_watch_directory()
        
        logger.info(f"Starting notification watch on: {self.watch_path}")
        self._running = True
        
        # Create watch task
        self._watch_task = asyncio.create_task(self._watch_loop())
        
        # Initial cleanup
        await self.cleanup_expired_notifications()

    async def stop_watching(self) -> None:
        """Stop watching for notifications."""
        if not self._running:
            return

        logger.info("Stopping notification watch")
        self._running = False
        
        if self._watch_task:
            self._watch_task.cancel()
            try:
                await self._watch_task
            except asyncio.CancelledError:
                pass
            self._watch_task = None

        # Run cleanup handlers
        for handler in self._cleanup_handlers:
            try:
                handler()
            except Exception as e:
                logger.error(f"Error in cleanup handler: {e}")

    async def _watch_loop(self) -> None:
        """Main watch loop using watchfiles."""
        try:
            async for changes in awatch(self.watch_path):
                if not self._running:
                    break
                    
                await self._handle_file_changes(changes)
                
                # Periodic cleanup
                if self.config.cleanup_expired:
                    await self.cleanup_expired_notifications()
                    
        except Exception as e:
            logger.error(f"Watch loop error: {e}")
            self.stats.increment_error()

    async def _handle_file_changes(self, changes: set[tuple[Change, str]]) -> None:
        """Handle file system changes."""
        for change_type, file_path in changes:
            path = Path(file_path)
            
            # Only process .notification files
            if not path.name.endswith('.notification'):
                continue
                
            # Only process new/modified files
            if change_type not in (Change.added, Change.modified):
                continue
                
            try:
                await self._process_notification_file(path)
            except Exception as e:
                logger.error(f"Failed to process notification file {path}: {e}")
                self.stats.increment_error()

    async def _process_notification_file(self, notification_file: Path) -> None:
        """Process a single notification file."""
        if not notification_file.exists():
            return

        try:
            # Read notification content
            content = notification_file.read_text(encoding='utf-8')
            notification = NotificationMessage.from_file_content(content)
            
            # Skip expired notifications
            if notification.is_expired():
                notification_file.unlink(missing_ok=True)
                return

            # Update stats
            self.stats.increment(notification)
            
            # Call handlers
            for handler in self._notification_handlers:
                try:
                    handler(notification)
                except Exception as e:
                    logger.error(f"Error in notification handler: {e}")

            logger.debug(f"Processed notification: {notification.title} (ID: {notification.id})")
            
            # Remove processed file
            notification_file.unlink(missing_ok=True)
            
        except Exception as e:
            logger.error(f"Failed to process notification file {notification_file}: {e}")
            self.stats.increment_error()
            # Don't remove file on error - might be temporary issue

    def show_desktop_notification(self, notification: NotificationMessage) -> None:
        """Show desktop notification using system tools."""
        if not self.config.desktop_notifications:
            return

        try:
            self._show_platform_notification(notification)
        except Exception as e:
            logger.warning(f"Failed to show desktop notification: {e}")

    def _show_platform_notification(self, notification: NotificationMessage) -> None:
        """Show platform-specific desktop notification."""
        import subprocess
        import sys

        title = notification.title
        message = notification.message
        
        # Truncate message if too long
        if len(message) > 200:
            message = message[:197] + "..."

        try:
            if sys.platform == "darwin":  # macOS
                subprocess.run([
                    "osascript", "-e",
                    f'display notification "{message}" with title "{title}"'
                ], check=False, capture_output=True)
                
            elif sys.platform == "linux":  # Linux
                # Try notify-send first
                if shutil.which("notify-send"):
                    urgency = self._get_linux_urgency(notification.level)
                    subprocess.run([
                        "notify-send", 
                        f"--urgency={urgency}",
                        title, 
                        message
                    ], check=False, capture_output=True)
                else:
                    logger.debug("notify-send not available for desktop notifications")
                    
            elif sys.platform == "win32":  # Windows
                # Try using Windows toast notifications
                try:
                    import plyer
                    plyer.notification.notify(
                        title=title,
                        message=message,
                        timeout=10
                    )
                except ImportError:
                    logger.debug("plyer not available for Windows notifications")
                    
        except Exception as e:
            logger.debug(f"Platform notification failed: {e}")

    def _get_linux_urgency(self, level: NotificationLevel) -> str:
        """Get Linux notify-send urgency level."""
        if level == NotificationLevel.CRITICAL:
            return "critical"
        elif level == NotificationLevel.NORMAL:
            return "normal"
        else:
            return "low"

    async def watch_notifications_async(self) -> AsyncGenerator[NotificationMessage, None]:
        """Async generator for watching notifications."""
        notifications_queue = asyncio.Queue()
        
        def queue_handler(notification: NotificationMessage) -> None:
            try:
                notifications_queue.put_nowait(notification)
            except asyncio.QueueFull:
                logger.warning("Notification queue full, dropping notification")

        # Add temporary handler
        self.add_notification_handler(queue_handler)
        
        try:
            # Start watching if not already running
            if not self._running:
                await self.start_watching()
                
            # Yield notifications as they come in
            while self._running:
                try:
                    notification = await asyncio.wait_for(
                        notifications_queue.get(), 
                        timeout=self.config.interval
                    )
                    yield notification
                except asyncio.TimeoutError:
                    # Continue watching
                    continue
                    
        finally:
            # Cleanup handler
            self.remove_notification_handler(queue_handler)