"""Rich console utilities for beautiful terminal output."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, TaskID
from rich.prompt import Confirm, Prompt
from rich.table import Table
from rich.text import Text

if TYPE_CHECKING:
    from ..models.worktree import WorktreeConfig


class AppConsole:
    """Centralized console management with Rich."""

    def __init__(self, force_terminal: bool | None = None) -> None:
        """Initialize console with optional terminal forcing."""
        self.console = Console(
            force_terminal=force_terminal,
            width=None,  # Auto-detect width
            legacy_windows=False,
        )

    def print(self, *args: Any, **kwargs: Any) -> None:
        """Print with rich formatting."""
        self.console.print(*args, **kwargs)

    def print_header(self, title: str, subtitle: str | None = None) -> None:
        """Print a styled header panel."""
        content = title
        if subtitle:
            content = f"{title}\n{subtitle}"

        self.console.print(Panel(content, style="bold blue", padding=(1, 2)))

    def print_success(self, message: str, prefix: str = "✓") -> None:
        """Print success message with green styling."""
        self.console.print(f"{prefix} {message}", style="bold green")

    def print_error(self, message: str, prefix: str = "✗") -> None:
        """Print error message with red styling."""
        # Create a console that writes to stderr for errors
        error_console = Console(stderr=True, force_terminal=self.console.is_terminal)
        error_console.print(f"{prefix} {message}", style="bold red")

    def print_warning(self, message: str, prefix: str = "⚠") -> None:
        """Print warning message with yellow styling."""
        self.console.print(f"{prefix} {message}", style="bold yellow")

    def print_info(self, message: str, prefix: str = "ℹ") -> None:
        """Print info message with blue styling."""
        self.console.print(f"{prefix} {message}", style="bold cyan")

    def print_step(
        self, message: str, step: int | None = None, total: int | None = None
    ) -> None:
        """Print step message with numbering."""
        if step is not None and total is not None:
            prefix = f"[{step}/{total}]"
        elif step is not None:
            prefix = f"[{step}]"
        else:
            prefix = "→"

        self.console.print(f"{prefix} {message}", style="bold white")

    def create_progress(
        self,
        description: str,
        total: float | None = None,
        start: bool = True,
    ) -> tuple[Progress, TaskID]:
        """Create a progress bar for long operations."""
        progress = Progress()
        task = progress.add_task(description, total=total)

        if start:
            progress.start()

        return progress, task

    def print_exception(self, exception: Exception | None = None) -> None:
        """Print exception with rich traceback."""
        self.console.print_exception()

    def print_worktree_table(self, worktrees: list[WorktreeConfig]) -> None:
        """Print formatted table of worktrees."""
        if not worktrees:
            self.print_info("No worktrees found")
            return

        table = Table(
            title="Git Worktrees", show_header=True, header_style="bold magenta"
        )
        table.add_column("Name", style="cyan", no_wrap=True)
        table.add_column("Branch", style="bright_blue", no_wrap=True)
        table.add_column("Description", style="green")
        table.add_column("Status", justify="center", style="white")
        table.add_column("Changes", justify="center", style="yellow")
        table.add_column("Age", justify="right", style="dim")

        for wt in worktrees:
            # Status icon and text
            if wt.status.value == "active":
                status_text = Text("● Active", style="green")
            elif wt.status.value == "inactive":
                status_text = Text("○ Inactive", style="dim")
            elif wt.status.value == "detached":
                status_text = Text("⚬ Detached", style="yellow")
            else:
                status_text = Text(f"? {wt.status.value}", style="red")

            # Changes indicator
            if wt.has_changes:
                if wt.uncommitted_changes > 0 and wt.unpushed_commits > 0:
                    changes_text = Text(
                        f"M{wt.uncommitted_changes}↑{wt.unpushed_commits}", style="red"
                    )
                elif wt.uncommitted_changes > 0:
                    changes_text = Text(f"M{wt.uncommitted_changes}", style="yellow")
                elif wt.unpushed_commits > 0:
                    changes_text = Text(f"↑{wt.unpushed_commits}", style="blue")
                else:
                    changes_text = Text("", style="dim")
            else:
                changes_text = Text("✓", style="green")

            # Age formatting
            if wt.age_days == 0:
                age_text = "today"
            elif wt.age_days == 1:
                age_text = "1 day"
            elif wt.age_days < 7:
                age_text = f"{wt.age_days} days"
            elif wt.age_days < 30:
                weeks = wt.age_days // 7
                age_text = f"{weeks}w"
            else:
                months = wt.age_days // 30
                age_text = f"{months}mo"

            table.add_row(
                wt.name,
                wt.branch,
                wt.description or "",
                status_text,
                changes_text,
                age_text,
            )

        self.console.print(table)

    def print_docker_build_results(self, results: dict[str, Any]) -> None:
        """Print Docker build results table."""
        if not results:
            self.print_info("No build results")
            return

        table = Table(
            title="Docker Build Results", show_header=True, header_style="bold magenta"
        )
        table.add_column("Target", style="cyan", no_wrap=True)
        table.add_column("Status", justify="center", style="white")
        table.add_column("Duration", justify="right", style="green")
        table.add_column("Image ID", style="dim", no_wrap=True)
        table.add_column("Error", style="red")

        for target_name, result in results.items():
            # Status with color coding
            if result.get("status") == "success":
                status_text = Text("✓ Success", style="green")
            elif result.get("status") == "failed":
                status_text = Text("✗ Failed", style="red")
            elif result.get("status") == "skipped":
                status_text = Text("⚬ Skipped", style="yellow")
            else:
                status_text = Text("? Unknown", style="dim")

            # Duration formatting
            duration = result.get("duration_seconds", 0)
            if duration < 60:
                duration_text = f"{duration:.1f}s"
            else:
                minutes = int(duration // 60)
                seconds = duration % 60
                duration_text = f"{minutes}m{seconds:.0f}s"

            # Image ID (shortened)
            image_id = result.get("image_id") or ""
            if image_id and len(image_id) > 12:
                image_id = image_id[:12]

            # Error message (truncated)
            error = result.get("error_message") or ""
            if error and len(error) > 50:
                error = error[:47] + "..."

            table.add_row(
                target_name,
                status_text,
                duration_text,
                image_id,
                error,
            )

        self.console.print(table)

    def confirm(self, message: str, default: bool = False) -> bool:
        """Simple confirmation prompt."""
        return Confirm.ask(message, default=default, console=self.console)

    def input(self, message: str, default: str = "") -> str:
        """Simple text input prompt."""
        return Prompt.ask(message, default=default, console=self.console)

    def status(self, message: str) -> Any:
        """Create a status context manager."""
        return self.console.status(message)


# Global console instance
console = AppConsole()
