"""Notification watcher command."""

from __future__ import annotations

import asyncio
import signal
from pathlib import Path

from ..models.notification import NotificationWatchConfig
from ..services.notification import NotificationService
from ..utils.console import console


async def notify_command(*, interval: float = 1.0) -> int:
    """Start notification watcher for host communication."""
    console.print_header("AI-SBX Notification Watcher")
    console.print_info("Watching for notifications from containers...")
    console.print_info("Press Ctrl+C to stop")

    # Create notification configuration
    config = NotificationWatchConfig(
        watch_directory="~/.ai_agents_sandbox/notifications",
        interval=interval,
        desktop_notifications=True,
        cleanup_expired=True,
    )

    # Initialize notification service
    notification_service = NotificationService(config)
    
    # Set up desktop notification handler
    def desktop_notification_handler(notification):
        """Handle notifications with desktop alerts."""
        notification_service.show_desktop_notification(notification)
        
        # Also log to console with color coding
        if notification.type.value == "error":
            console.print_error(f"[{notification.timestamp.strftime('%H:%M:%S')}] ERROR: {notification.title}")
        elif notification.type.value == "warning":
            console.print_warning(f"[{notification.timestamp.strftime('%H:%M:%S')}] WARNING: {notification.title}")
        elif notification.type.value == "success":
            console.print_success(f"[{notification.timestamp.strftime('%H:%M:%S')}] SUCCESS: {notification.title}")
        else:
            console.print_info(f"[{notification.timestamp.strftime('%H:%M:%S')}] {notification.type.value.upper()}: {notification.title}")
        
        if notification.message:
            # Indent message content
            for line in notification.message.split('\n'):
                if line.strip():
                    console.print_info(f"  {line}")

    # Add notification handler
    notification_service.add_notification_handler(desktop_notification_handler)
    
    # Set up graceful shutdown
    shutdown_event = asyncio.Event()
    
    def signal_handler():
        """Handle shutdown signals."""
        console.print_info("Shutdown signal received, stopping watcher...")
        shutdown_event.set()

    # Register signal handlers
    if hasattr(signal, 'SIGTERM'):
        signal.signal(signal.SIGTERM, lambda s, f: signal_handler())
    if hasattr(signal, 'SIGINT'):
        signal.signal(signal.SIGINT, lambda s, f: signal_handler())

    try:
        console.print_step(f"Watching directory: {notification_service.watch_path}")
        console.print_info(f"Watch interval: {interval} seconds")
        console.print_info("Notification watcher started successfully")
        
        # Start the notification service
        await notification_service.start_watching()
        
        # Wait for shutdown signal
        await shutdown_event.wait()
        
        return 0

    except KeyboardInterrupt:
        console.print_info("Notification watcher stopped by user")
        return 0
    except Exception as e:
        console.print_error(f"Notification watcher failed: {e}")
        return 1
    finally:
        # Clean shutdown
        try:
            await notification_service.stop_watching()
            console.print_success("Notification watcher stopped cleanly")
        except Exception as e:
            console.print_warning(f"Error during shutdown: {e}")
            
        # Show final statistics
        stats = notification_service.stats
        if stats.total_processed > 0:
            console.print_step("Session Statistics:")
            console.print_info(f"Total notifications processed: {stats.total_processed}")
            console.print_info(f"Errors: {stats.errors}")
            if stats.by_level:
                console.print_info("By level:")
                for level, count in stats.by_level.items():
                    console.print_info(f"  {level.value}: {count}")
            if stats.by_type:
                console.print_info("By type:")
                for ntype, count in stats.by_type.items():
                    console.print_info(f"  {ntype.value}: {count}")

