"""Shell command execution utilities."""

from __future__ import annotations

import asyncio
import os
import shlex
import shutil
import subprocess
import time
from pathlib import Path

from pydantic import BaseModel

from ..exceptions import SystemError


class CommandResult(BaseModel):
    """Result of a shell command execution."""

    command: str
    exit_code: int
    stdout: str
    stderr: str
    duration_seconds: float

    @property
    def success(self) -> bool:
        """Check if command succeeded (exit code 0)."""
        return self.exit_code == 0

    @property
    def failed(self) -> bool:
        """Check if command failed (non-zero exit code)."""
        return self.exit_code != 0

    def check(self) -> CommandResult:
        """Raise SystemError if command failed."""
        if self.failed:
            raise SystemError(
                f"Command failed with exit code {self.exit_code}: {self.command}",
                command=self.command,
                exit_code=self.exit_code,
                stdout=self.stdout,
                stderr=self.stderr,
            )
        return self


def run_command(
    command: str | list[str],
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    timeout: float | None = None,
    capture_output: bool = True,
    check: bool = False,
    shell: bool = False,
) -> CommandResult:
    """Run a shell command synchronously."""

    start_time = time.time()

    # Prepare command
    if isinstance(command, str):
        cmd = command if shell else shlex.split(command)
    else:
        cmd = command
        if shell:
            cmd = " ".join(shlex.quote(arg) for arg in cmd)

    try:
        result = subprocess.run(
            cmd,
            check=False, cwd=cwd,
            env=env,
            timeout=timeout,
            capture_output=capture_output,
            text=True,
            shell=shell,
        )

        duration = time.time() - start_time

        command_result = CommandResult(
            command=str(command),
            exit_code=result.returncode,
            stdout=result.stdout or "",
            stderr=result.stderr or "",
            duration_seconds=duration,
        )

        if check:
            command_result.check()

        return command_result

    except subprocess.TimeoutExpired as e:
        duration = time.time() - start_time
        raise SystemError(
            f"Command timed out after {timeout}s: {command}",
            command=str(command),
            exit_code=-1,
            stdout=e.stdout or "",
            stderr=e.stderr or "",
            details={"timeout": timeout, "duration": duration},
        ) from e

    except subprocess.CalledProcessError as e:
        duration = time.time() - start_time
        command_result = CommandResult(
            command=str(command),
            exit_code=e.returncode,
            stdout=e.stdout or "",
            stderr=e.stderr or "",
            duration_seconds=duration,
        )

        if check:
            command_result.check()

        return command_result

    except OSError as e:
        duration = time.time() - start_time
        raise SystemError(
            f"Failed to execute command: {e}",
            command=str(command),
            exit_code=-1,
            stdout="",
            stderr=str(e),
            details={"duration": duration},
        ) from e


async def run_command_async(
    command: str | list[str],
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    timeout: float | None = None,
    shell: bool = False,
) -> CommandResult:
    """Run a shell command asynchronously."""
    start_time = asyncio.get_event_loop().time()

    # Prepare command
    if isinstance(command, str):
        if shell:
            cmd = command
            create_subprocess = asyncio.create_subprocess_shell
        else:
            cmd = shlex.split(command)
            create_subprocess = asyncio.create_subprocess_exec
    else:
        cmd = command
        if shell:
            cmd = " ".join(shlex.quote(arg) for arg in cmd)
            create_subprocess = asyncio.create_subprocess_shell
        else:
            create_subprocess = asyncio.create_subprocess_exec

    try:
        if shell:
            process = await create_subprocess(
                cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=cwd,
                env=env,
            )
        else:
            process = await create_subprocess(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=cwd,
                env=env,
            )

        try:
            stdout, stderr = await asyncio.wait_for(
                process.communicate(), timeout=timeout
            )
        except TimeoutError as e:
            process.kill()
            await process.wait()
            duration = asyncio.get_event_loop().time() - start_time
            raise SystemError(
                f"Command timed out after {timeout}s: {command}",
                command=str(command),
                exit_code=-1,
                stdout="",
                stderr="Timeout",
                details={"timeout": timeout, "duration": duration},
            ) from e

        duration = asyncio.get_event_loop().time() - start_time

        return CommandResult(
            command=str(command),
            exit_code=process.returncode or 0,
            stdout=stdout.decode() if stdout else "",
            stderr=stderr.decode() if stderr else "",
            duration_seconds=duration,
        )

    except OSError as e:
        duration = asyncio.get_event_loop().time() - start_time
        raise SystemError(
            f"Failed to execute command: {e}",
            command=str(command),
            exit_code=-1,
            stdout="",
            stderr=str(e),
            details={"duration": duration},
        ) from e


async def run_commands_parallel(
    commands: list[str | list[str]],
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    timeout: float | None = None,
    max_concurrency: int = 5,
) -> list[CommandResult]:
    """Run multiple commands in parallel with concurrency limit."""
    semaphore = asyncio.Semaphore(max_concurrency)

    async def run_with_semaphore(cmd: str | list[str]) -> CommandResult:
        async with semaphore:
            return await run_command_async(cmd, cwd=cwd, env=env, timeout=timeout)

    tasks = [run_with_semaphore(cmd) for cmd in commands]
    return await asyncio.gather(*tasks)


def which(command: str) -> Path | None:
    """Find executable in PATH, similar to Unix 'which' command."""

    result = shutil.which(command)
    return Path(result) if result else None


def is_executable(path: Path) -> bool:
    """Check if a path is an executable file."""
    return path.exists() and path.is_file() and path.stat().st_mode & 0o111 != 0


def quote_shell_arg(arg: str) -> str:
    """Quote a shell argument for safe usage."""
    return shlex.quote(arg)


def split_shell_command(command: str) -> list[str]:
    """Split a shell command into arguments."""
    return shlex.split(command)


def get_shell() -> str:
    """Get the current user's shell."""

    return os.environ.get("SHELL", "/bin/bash")


def run_in_shell(
    command: str,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    timeout: float | None = None,
    check: bool = False,
) -> CommandResult:
    """Run command in user's shell."""
    shell = get_shell()
    return run_command(
        [shell, "-c", command],
        cwd=cwd,
        env=env,
        timeout=timeout,
        check=check,
    )


async def run_in_shell_async(
    command: str,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    timeout: float | None = None,
) -> CommandResult:
    """Run command in user's shell asynchronously."""
    shell = get_shell()
    return await run_command_async(
        [shell, "-c", command],
        cwd=cwd,
        env=env,
        timeout=timeout,
    )


def format_command_for_display(command: str | list[str]) -> str:
    """Format command for display in logs/UI."""
    if isinstance(command, str):
        return command
    return " ".join(quote_shell_arg(arg) for arg in command)


class ShellEnvironment:
    """Manage shell environment variables."""

    def __init__(self, base_env: dict[str, str] | None = None) -> None:
        """Initialize with base environment (defaults to os.environ)."""

        self._env = dict(base_env or os.environ)

    def set(self, key: str, value: str) -> None:
        """Set environment variable."""
        self._env[key] = value

    def get(self, key: str, default: str | None = None) -> str | None:
        """Get environment variable."""
        return self._env.get(key, default)

    def update(self, env: dict[str, str]) -> None:
        """Update environment with new variables."""
        self._env.update(env)

    def to_dict(self) -> dict[str, str]:
        """Get environment as dictionary."""
        return self._env.copy()

    def extend_path(self, *paths: str | Path) -> None:
        """Add paths to PATH environment variable."""
        current_path = self._env.get("PATH", "")
        new_paths = [str(p) for p in paths]

        all_paths = [*new_paths, current_path] if current_path else new_paths

        self._env["PATH"] = ":".join(all_paths)
