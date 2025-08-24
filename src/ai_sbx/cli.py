"""Main CLI application using cyclopts."""

from __future__ import annotations

import asyncio
import logging
import platform
import sys
import traceback
from pathlib import Path
from typing import Annotated

import cyclopts
import docker
import git
from rich.logging import RichHandler

from . import __version__
from .commands import (
    build_command,
    config,
    init_command,
    install_command,
    notify_command,
    worktree_command,
)
from .exceptions import AISbxError
from .utils.console import console
from .utils.paths import get_ai_sbx_data_dir

# Create main CLI app
app = cyclopts.App(
    name="ai-sbx",
    help="AI Agents Sandbox CLI - Modern Python replacement for bash scripts",
    version=__version__,
)


def setup_logging(verbose: bool = False) -> None:
    """Setup logging with Rich handler and file logging."""
    level = logging.DEBUG if verbose else logging.INFO

    # Ensure log directory exists
    log_dir = get_ai_sbx_data_dir() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    # Set up formatters
    console_formatter = logging.Formatter("%(message)s")
    file_formatter = logging.Formatter(
        "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Console handler with Rich
    console_handler = RichHandler(
        rich_tracebacks=True,
        show_path=verbose,
        show_time=verbose,
        markup=True,
    )
    console_handler.setLevel(level)
    console_handler.setFormatter(console_formatter)

    # File handler for persistent logging
    log_file = log_dir / "ai-sbx.log"
    file_handler = logging.FileHandler(log_file, mode="a", encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(file_formatter)

    # Configure root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.DEBUG)

    # Remove any existing handlers
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)

    # Add our handlers
    root_logger.addHandler(console_handler)
    root_logger.addHandler(file_handler)

    # Configure specific loggers
    logging.getLogger("docker").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("git").setLevel(logging.WARNING)

    if verbose:
        console.print_info(f"Logging to: {log_file}")


async def safe_command_wrapper(func, *args, **kwargs):
    """Wrapper for safe command execution with error handling."""
    logger = logging.getLogger(__name__)

    try:
        logger.debug(f"Executing command: {func.__name__}")
        logger.debug(f"Args: {args}")
        logger.debug(f"Kwargs: {kwargs}")

        if asyncio.iscoroutinefunction(func):
            result = await func(*args, **kwargs)
        else:
            result = func(*args, **kwargs)

        logger.debug(f"Command {func.__name__} completed successfully")
        return result

    except AISbxError as e:
        # Log detailed error information
        logger.error(f"AI-SBX error in {func.__name__}: {e}")
        logger.debug(
            f"Error details: {e.details if hasattr(e, 'details') else 'No details'}"
        )

        # Print user-friendly error
        console.print_error(str(e))

        if logging.getLogger().level == logging.DEBUG:
            console.print_exception()

        return 1

    except KeyboardInterrupt:
        logger.info(f"Command {func.__name__} cancelled by user")
        console.print_warning("Operation cancelled by user")
        return 130

    except Exception as e:
        # Log full exception details
        logger.error(f"Unexpected error in {func.__name__}: {e}")
        logger.debug(f"Full traceback: {traceback.format_exc()}")

        # Print user-friendly error
        console.print_error(f"Unexpected error: {e}")

        if logging.getLogger().level == logging.DEBUG:
            console.print_exception()
        else:
            console.print_info("Run with --verbose for detailed error information")

        return 1


# Worktree commands are registered as a group below in main()


@app.command
def init(
    path: Annotated[
        Path | None,
        cyclopts.Parameter(
            help="Project path to initialize (default: current directory)"
        ),
    ] = None,
    *,
    force: Annotated[
        bool, cyclopts.Parameter(help="Force overwrite existing configuration")
    ] = False,
    verbose: Annotated[bool, cyclopts.Parameter(help="Enable verbose output")] = False,
) -> int:
    """Initialize project with ai-sbx configuration."""
    setup_logging(verbose)
    return asyncio.run(safe_command_wrapper(init_command, path, force=force))


@app.command
def notify(
    *,
    interval: Annotated[
        float, cyclopts.Parameter(help="File watch interval in seconds")
    ] = 1.0,
    verbose: Annotated[bool, cyclopts.Parameter(help="Enable verbose output")] = False,
) -> int:
    """Start notification watcher for host communication."""
    setup_logging(verbose)
    return asyncio.run(safe_command_wrapper(notify_command, interval=interval))


@app.command
def build(
    targets: Annotated[
        list[str] | None, cyclopts.Parameter(help="Build targets (default: all)")
    ] = None,
    *,
    force: Annotated[bool, cyclopts.Parameter(help="Force rebuild all images")] = False,
    verify: Annotated[
        bool, cyclopts.Parameter(help="Verify images exist after build")
    ] = False,
    tag: Annotated[str, cyclopts.Parameter(help="Image tag")] = "latest",
    registry: Annotated[
        str, cyclopts.Parameter(help="Docker registry")
    ] = "ai-agents-sandbox",
    parallel: Annotated[int, cyclopts.Parameter(help="Max parallel builds")] = 3,
    verbose: Annotated[bool, cyclopts.Parameter(help="Enable verbose output")] = False,
) -> int:
    """Build Docker images using docker-bake or direct docker build."""
    setup_logging(verbose)
    return asyncio.run(
        safe_command_wrapper(
            build_command,
            targets=targets or [],
            force=force,
            verify=verify,
            tag=tag,
            registry=registry,
            parallel=parallel,
        )
    )


@app.command
def install(
    *,
    skip_build: Annotated[
        bool, cyclopts.Parameter(help="Skip Docker image build")
    ] = False,
    skip_scripts: Annotated[
        bool, cyclopts.Parameter(help="Skip script installation")
    ] = False,
    verify: Annotated[
        bool, cyclopts.Parameter(help="Verify installation after completion")
    ] = True,
    verbose: Annotated[bool, cyclopts.Parameter(help="Enable verbose output")] = False,
) -> int:
    """System-wide installation of ai-sbx commands and Docker images."""
    setup_logging(verbose)
    return asyncio.run(
        safe_command_wrapper(
            install_command,
            skip_build=skip_build,
            skip_scripts=skip_scripts,
            verify=verify,
        )
    )


@app.command
def version() -> None:
    """Show version information."""
    console.print(f"ai-sbx version {__version__}")

    # Show additional version information
    try:

        console.print(f"Python {platform.python_version()}")
        console.print(f"Platform: {platform.system()} {platform.release()}")

        # Docker version
        try:
            client = docker.from_env()
            docker_version = client.version()["Version"]
            console.print(f"Docker: {docker_version}")
            client.close()
        except Exception:
            console.print("Docker: Not available")

        # Git version
        try:
            git.Repo()
            console.print(f"Git: {git.__version__}")
        except Exception:
            console.print("Git: Not available")

    except Exception as e:
        console.print_warning(f"Could not gather version information: {e}")


def main() -> int:
    """Main entry point for the CLI."""
    try:
        # Register subcommand groups
        app.command(worktree_command, name="worktree")
        app.command(config, name="config")

        # Parse and execute
        result = app()

        # Ensure we return an integer exit code
        if result is None:
            return 0
        elif isinstance(result, bool):
            return 0 if result else 1
        elif isinstance(result, int):
            return result
        else:
            return 0

    except KeyboardInterrupt:
        console.print_warning("\nOperation cancelled by user")
        return 130
    except SystemExit as e:
        # Handle sys.exit() calls
        return e.code if e.code is not None else 0
    except Exception as e:
        # Set up basic logging for fatal errors
        logging.basicConfig(
            level=logging.ERROR,
            handlers=[RichHandler(rich_tracebacks=True)],
        )
        logger = logging.getLogger(__name__)
        logger.error(f"Fatal error: {e}")
        logger.debug(f"Full traceback: {traceback.format_exc()}")

        console.print_error(f"Fatal error: {e}")
        console.print_info(
            "This is likely a bug. Please report it with the error details."
        )

        return 1


if __name__ == "__main__":
    sys.exit(main())
