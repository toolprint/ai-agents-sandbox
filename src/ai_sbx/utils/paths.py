"""Path utilities for project and configuration management."""

from __future__ import annotations

import os
from pathlib import Path

from ..exceptions import ConfigurationError


def get_home_dir() -> Path:
    """Get user home directory."""
    return Path.home()


def get_ai_sbx_config_dir() -> Path:
    """Get ai-sbx configuration directory."""
    # Follow XDG Base Directory specification
    if config_home := os.environ.get("XDG_CONFIG_HOME"):
        return Path(config_home) / "ai-sbx"

    return get_home_dir() / ".config" / "ai-sbx"


def get_ai_sbx_data_dir() -> Path:
    """Get ai-sbx data directory."""
    # Follow XDG Base Directory specification
    if data_home := os.environ.get("XDG_DATA_HOME"):
        return Path(data_home) / "ai-sbx"

    return get_home_dir() / ".local" / "share" / "ai-sbx"


def get_ai_sbx_cache_dir() -> Path:
    """Get ai-sbx cache directory."""
    # Follow XDG Base Directory specification
    if cache_home := os.environ.get("XDG_CACHE_HOME"):
        return Path(cache_home) / "ai-sbx"

    return get_home_dir() / ".cache" / "ai-sbx"


def get_system_config_dir() -> Path:
    """Get system-wide configuration directory."""
    return Path("/usr/local/share/ai-agents-sandbox")


def ensure_directory(path: Path, mode: int = 0o755) -> Path:
    """Ensure directory exists with proper permissions."""
    try:
        path.mkdir(parents=True, exist_ok=True, mode=mode)
        return path
    except OSError as e:
        raise ConfigurationError(
            f"Failed to create directory {path}: {e}",
            details={"path": str(path), "mode": oct(mode)},
        ) from e


def find_project_root(start_path: Path | None = None) -> Path | None:
    """Find project root by looking for .git or devcontainer markers."""
    if start_path is None:
        start_path = Path.cwd()

    current = start_path.resolve()

    # Look for git repository root
    while current != current.parent:
        if (current / ".git").exists():
            return current
        current = current.parent

    # If no .git found, look for .devcontainer
    current = start_path.resolve()
    while current != current.parent:
        if (current / ".devcontainer").exists():
            return current
        current = current.parent

    # If neither found, return None
    return None


def get_project_config_path(project_root: Path | None = None) -> Path | None:
    """Get project-specific configuration file path."""
    if project_root is None:
        project_root = find_project_root()

    if project_root is None:
        return None

    # Check for ai-sbx config in .devcontainer directory
    devcontainer_config = project_root / ".devcontainer" / "ai-sbx.toml"
    if devcontainer_config.exists():
        return devcontainer_config

    # Check for ai-sbx config in project root
    root_config = project_root / "ai-sbx.toml"
    if root_config.exists():
        return root_config

    return None


def get_worktree_parent_dir(project_root: Path) -> Path:
    """Get the parent directory where worktrees should be created."""
    # Worktrees are created in the parent of the project root
    # e.g., if project is at /home/user/myproject
    # worktrees go in /home/user/myproject-worktree-name
    return project_root.parent


def generate_worktree_path(project_root: Path, worktree_name: str) -> Path:
    """Generate path for a new worktree."""
    parent_dir = get_worktree_parent_dir(project_root)
    project_name = project_root.name
    return parent_dir / f"{project_name}-{worktree_name}"


def is_inside_worktree(path: Path | None = None) -> bool:
    """Check if current path is inside a git worktree (not main repo)."""
    if path is None:
        path = Path.cwd()

    git_dir = find_git_dir(path)
    if git_dir is None:
        return False

    # If .git is a file (not directory), we're in a worktree
    git_path = path / ".git"
    while git_path.parent != git_path.parent.parent:
        if git_path.exists():
            if git_path.is_file():
                return True
            if git_path.is_dir():
                return False
        git_path = git_path.parent / ".git"

    return False


def find_git_dir(start_path: Path | None = None) -> Path | None:
    """Find the .git directory for the current repository."""
    if start_path is None:
        start_path = Path.cwd()

    current = start_path.resolve()

    while current != current.parent:
        git_path = current / ".git"
        if git_path.exists():
            if git_path.is_dir():
                return git_path
            elif git_path.is_file():
                # This is a worktree, read the gitdir from the file
                try:
                    gitdir = git_path.read_text().strip()
                    if gitdir.startswith("gitdir: "):
                        gitdir = gitdir[8:]  # Remove 'gitdir: ' prefix
                        return Path(gitdir).resolve()
                except (OSError, ValueError):
                    pass
        current = current.parent

    return None


def get_notification_dir() -> Path:
    """Get notification directory for host communication."""
    # This should match the volume mount in devcontainer
    return get_home_dir() / ".ai_agents_sandbox" / "notifications"


def get_logs_dir() -> Path:
    """Get logs directory."""
    return get_home_dir() / ".ai_agents_sandbox" / "logs"


def normalize_path(path: str | Path) -> Path:
    """Normalize a path string or Path object."""
    if isinstance(path, str):
        # Handle tilde expansion
        if path.startswith("~"):
            path = str(Path(path).expanduser())
        path = Path(path)

    return path.resolve()


def relative_to_home(path: Path) -> str:
    """Get path relative to home directory, with ~ prefix."""
    try:
        rel_path = path.relative_to(get_home_dir())
        return f"~/{rel_path}"
    except ValueError:
        # Path is not under home directory
        return str(path)


def is_subpath(parent: Path, child: Path) -> bool:
    """Check if child is a subpath of parent."""
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def find_files_with_extension(
    directory: Path, extension: str, recursive: bool = True
) -> list[Path]:
    """Find all files with given extension in directory."""
    if not directory.exists() or not directory.is_dir():
        return []

    pattern = (
        f"**/*.{extension.lstrip('.')}" if recursive else f"*.{extension.lstrip('.')}"
    )
    return list(directory.glob(pattern))


def get_worktrees_base_dir(base_dir: Path | None = None) -> Path:
    """Get worktrees base directory with fallback to default."""
    if base_dir is not None:
        return base_dir.expanduser().resolve()
    
    return get_home_dir() / ".ai-sandbox" / "worktrees"


def parse_branch_to_path(branch: str, prefix: str = "") -> str:
    """Parse branch name to filesystem-safe path after removing prefix.
    
    Args:
        branch: Full branch name (e.g., "ai-sbx/feat/new-ui")
        prefix: Branch prefix to remove (e.g., "ai-sbx/")
        
    Returns:
        Filesystem path (e.g., "feat/new-ui")
    """
    # Remove prefix if present
    branch_path = branch
    if prefix and branch.startswith(prefix):
        branch_path = branch[len(prefix):]
    
    # Ensure no leading/trailing slashes
    branch_path = branch_path.strip("/")
    
    # Replace any remaining unsafe characters (though git branches should be safe)
    # Keep alphanumeric, hyphens, underscores, and forward slashes
    import re
    branch_path = re.sub(r'[^\w\-/]', '-', branch_path)
    
    return branch_path


def generate_worktree_path_v2(
    repo_name: str, 
    branch: str, 
    base_dir: Path | None = None,
    branch_prefix: str = "ai-sbx/",
    dir_pattern: str = "{repo_name}/{branch_path}"
) -> Path:
    """Generate path for a new worktree using the new strategy.
    
    Args:
        repo_name: Repository name
        branch: Full branch name with prefix
        base_dir: Base directory for worktrees (defaults to ~/.ai-sandbox/worktrees)
        branch_prefix: Branch prefix to strip (defaults to "ai-sbx/")
        dir_pattern: Directory pattern with placeholders (defaults to "{repo_name}/{branch_path}")
        
    Returns:
        Full path to worktree directory
        
    Example:
        generate_worktree_path_v2(
            "ai-agents-sandbox", 
            "ai-sbx/feat/new-ui",
            dir_pattern="{repo_name}/{branch_path}"
        )
        # Returns: ~/.ai-sandbox/worktrees/ai-agents-sandbox/feat/new-ui
    """
    worktrees_base = get_worktrees_base_dir(base_dir)
    branch_path = parse_branch_to_path(branch, branch_prefix)
    
    # Format the directory pattern
    formatted_path = dir_pattern.format(
        repo_name=repo_name,
        branch_path=branch_path
    )
    
    return worktrees_base / formatted_path


def get_repo_name_from_path(project_root: Path) -> str:
    """Extract repository name from project root path."""
    return project_root.name


def get_repo_name_from_git_remote(project_root: Path) -> str | None:
    """Extract repository name from git remote URL."""
    try:
        import subprocess
        result = subprocess.run(
            ["git", "remote", "get-url", "origin"],
            cwd=project_root,
            capture_output=True,
            text=True,
            timeout=5
        )
        
        if result.returncode == 0:
            remote_url = result.stdout.strip()
            
            # Extract repo name from various URL formats:
            # https://github.com/user/repo.git -> repo
            # git@github.com:user/repo.git -> repo
            # https://github.com/user/repo -> repo
            if remote_url:
                # Remove .git suffix if present
                if remote_url.endswith('.git'):
                    remote_url = remote_url[:-4]
                
                # Extract the last part after / or :
                repo_name = remote_url.split('/')[-1]
                if ':' in repo_name:
                    repo_name = repo_name.split(':')[-1]
                
                return repo_name
    except Exception:
        pass
    
    return None


def migrate_legacy_worktree_path(
    legacy_path: Path,
    repo_name: str,
    branch: str,
    base_dir: Path | None = None,
    branch_prefix: str = "ai-sbx/",
    dir_pattern: str = "{repo_name}/{branch_path}"
) -> Path:
    """Calculate new path for a legacy worktree without moving files.
    
    This function helps with migration from old path structure to new one.
    """
    return generate_worktree_path_v2(repo_name, branch, base_dir, branch_prefix, dir_pattern)
