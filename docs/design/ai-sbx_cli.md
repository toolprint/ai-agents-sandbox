# Modern Python CLI Design with Cyclopts

## Overview

This document describes the design for replacing the current bash-based `ai-sbx` command suite with a modern Python CLI using cyclopts and Pydantic v2. The new CLI maintains full backward compatibility while providing improved user experience, type safety, and maintainability.

## Goals

### Primary Goals
- **Single Binary**: Replace multiple bash scripts with one Python CLI
- **Type Safety**: Use Pydantic v2 for configuration validation
- **Modern UX**: Rich terminal output, progress bars, better error messages
- **Maintainability**: Testable, well-structured Python code
- **Performance**: Async operations for parallel tasks

### Secondary Goals
- **Docker Bake**: Convert build.sh to declarative docker-bake.hcl
- **Shell Completions**: Auto-generated from CLI structure
- **Configuration Management**: YAML/TOML support with validation
- **Extensibility**: Plugin architecture for future enhancements

## Architecture

### Project Structure

```
ai-agents-sandbox/
├── pyproject.toml              # Modern Python packaging
├── uv.lock                     # uv lockfile
├── .ruff.toml                  # Ruff configuration
├── docker-bake.hcl             # Docker build orchestration
├── src/
│   └── ai_sbx/
│       ├── __init__.py         # Package version
│       ├── __main__.py         # Entry point for python -m ai_sbx
│       ├── cli.py              # Main CLI with cyclopts
│       ├── exceptions.py       # Custom exceptions
│       ├── commands/           # Command implementations
│       │   ├── __init__.py
│       │   ├── worktree.py    # Git worktree management
│       │   ├── init.py        # Project initialization
│       │   ├── notify.py      # Notification watcher
│       │   ├── build.py       # Docker image building
│       │   └── install.py     # System installation
│       ├── models/             # Pydantic data models
│       │   ├── __init__.py
│       │   ├── config.py      # Configuration models
│       │   ├── worktree.py    # Worktree data models
│       │   └── docker.py      # Docker-related models
│       ├── services/           # Business logic services
│       │   ├── __init__.py
│       │   ├── docker.py      # Docker operations
│       │   ├── git.py         # Git operations
│       │   ├── system.py      # System operations
│       │   └── ide.py         # IDE detection and launching
│       └── utils/              # Utility modules
│           ├── __init__.py
│           ├── console.py     # Rich console output
│           ├── paths.py       # Path utilities
│           ├── shell.py       # Shell command execution
│           └── async_utils.py # Async utilities
└── docs/
    └── design/
        └── cyclopts-cli.md    # This document
```

### Technology Stack

- **CLI Framework**: cyclopts 2.9+
- **Data Validation**: Pydantic v2.5+
- **Terminal UI**: Rich 13.7+
- **Interactive Prompts**: questionary 2.0+
- **Build System**: hatchling
- **Package Manager**: uv
- **Linting/Formatting**: ruff
- **Docker Integration**: docker-py 7.0+
- **Git Integration**: GitPython 3.1+

## Command Structure

### Current Bash Commands → New Python CLI

| Current Bash Script | New Python Command | Description |
|---------------------|-------------------|-------------|
| `ai-sbx-create-task-worktree` | `ai-sbx worktree create` | Create new task worktree |
| `ai-sbx-connect-task-worktree` | `ai-sbx worktree connect` | Connect to existing worktree |
| `ai-sbx-remove-task-worktree` | `ai-sbx worktree remove` | Remove worktrees |
| `ai-sbx worktree list` | `ai-sbx worktree list` | List all worktrees |
| `ai-sbx-init-project` | `ai-sbx init` | Initialize project |
| `ai-sbx-notify-watch` | `ai-sbx notify` | Start notification watcher |
| `./images/build.sh` | `ai-sbx build` | Build Docker images |
| `./install.sh` | `ai-sbx install` | System-wide installation |

### CLI Command Tree

```
ai-sbx
├── worktree
│   ├── create <description>     # Create new task worktree
│   ├── connect                  # Interactive worktree selection
│   ├── remove [names...]        # Remove one or more worktrees
│   └── list                     # List all worktrees with status
├── init [path]                  # Initialize project permissions
├── notify                       # Start notification watcher
├── build
│   ├── all                      # Build all Docker images
│   ├── devcontainer            # Build specific image
│   ├── tinyproxy               # Build proxy images
│   ├── docker-dind             # Build Docker-in-Docker
│   ├── --verify                # Verify images exist
│   ├── --force                 # Force rebuild
│   └── --tag <version>         # Build with specific tag
├── install                      # System-wide installation
│   ├── --skip-build            # Skip Docker image build
│   ├── --skip-scripts          # Skip script installation
│   └── --verify                # Verify installation
└── --version                    # Show version information
```

## Data Models

### Configuration Models (Pydantic v2)

```python
# models/config.py
from pydantic import BaseModel, Field, DirectoryPath, validator
from pathlib import Path
from typing import Optional, List
from enum import Enum

class IDEType(str, Enum):
    VSCODE = "vscode"
    PYCHARM = "pycharm"
    RIDER = "rider"
    GOLAND = "goland"
    DEVCONTAINER = "devcontainer"

class ProjectConfig(BaseModel):
    """Project configuration with validation."""
    project_name: str = Field(..., min_length=1, description="Project name")
    project_dir: DirectoryPath = Field(..., description="Project directory path")
    compose_project_name: str = Field(..., description="Docker Compose project name")
    preferred_ide: Optional[IDEType] = Field(IDEType.VSCODE, description="Preferred IDE")
    upstream_proxy: Optional[str] = Field(None, description="Upstream proxy URL")
    user_whitelist_domains: List[str] = Field(default_factory=list, description="Custom domains")
    
    @validator('compose_project_name')
    def validate_compose_name(cls, v):
        # Docker Compose project names must be lowercase and alphanumeric
        return v.lower().replace('-', '').replace('_', '')

class WorktreeConfig(BaseModel):
    """Git worktree configuration."""
    name: str
    path: Path
    branch: str
    description: Optional[str] = None
    created_at: datetime
    last_modified: datetime
    is_active: bool = True

class DockerImageConfig(BaseModel):
    """Docker image build configuration."""
    name: str
    dockerfile_path: Path
    context_path: Path
    build_args: dict[str, str] = Field(default_factory=dict)
    tags: List[str] = Field(default_factory=list)
    depends_on: List[str] = Field(default_factory=list)
```

### Service Layer Architecture

```python
# services/git.py
from typing import List, Optional
import git
from pathlib import Path
from ..models.worktree import WorktreeConfig

class GitService:
    """Git operations service."""
    
    def __init__(self, repo_path: Path):
        self.repo = git.Repo(repo_path)
    
    async def create_worktree(
        self, 
        name: str, 
        branch: str, 
        description: Optional[str] = None
    ) -> WorktreeConfig:
        """Create a new git worktree asynchronously."""
        # Implementation details...
    
    async def list_worktrees(self) -> List[WorktreeConfig]:
        """List all worktrees with status."""
        # Implementation details...
    
    async def remove_worktree(self, name: str, remove_branch: bool = False) -> None:
        """Remove worktree and optionally its branch."""
        # Implementation details...

# services/docker.py
class DockerService:
    """Docker operations service."""
    
    async def build_image(self, config: DockerImageConfig) -> None:
        """Build Docker image with progress reporting."""
        # Implementation details...
    
    async def build_all_images(self, force: bool = False) -> None:
        """Build all images in dependency order."""
        # Implementation details...
```

## Docker Bake Configuration

### Converting build.sh to docker-bake.hcl

The current `images/build.sh` script will be replaced with a declarative `docker-bake.hcl` file:

```hcl
# docker-bake.hcl

variable "IMAGE_TAG" {
  default = "latest"
}

variable "REGISTRY" {
  default = "ai-agents-sandbox"
}

# Build groups for different use cases
group "default" {
  targets = ["devcontainer", "tinyproxy", "docker-dind"]
}

group "all" {
  targets = [
    "tinyproxy-base",
    "devcontainer", 
    "tinyproxy",
    "tinyproxy-registry",
    "docker-dind",
    "devcontainer-dotnet",
    "devcontainer-golang"
  ]
}

group "proxy" {
  targets = ["tinyproxy-base", "tinyproxy", "tinyproxy-registry"]
}

# Base images
target "tinyproxy-base" {
  context = "."
  dockerfile = "images/tinyproxy-base/Dockerfile"
  tags = ["${REGISTRY}/tinyproxy-base:${IMAGE_TAG}"]
  args = {
    IMAGE_TAG = "${IMAGE_TAG}"
  }
}

target "devcontainer" {
  context = "."
  dockerfile = "images/devcontainer-base/Dockerfile"
  tags = ["${REGISTRY}/devcontainer:${IMAGE_TAG}"]
  args = {
    IMAGE_TAG = "${IMAGE_TAG}"
  }
}

# Derived images
target "tinyproxy" {
  contexts = {
    base = "target:tinyproxy-base"
  }
  context = "."
  dockerfile = "images/tinyproxy/Dockerfile"
  tags = ["${REGISTRY}/tinyproxy:${IMAGE_TAG}"]
  args = {
    IMAGE_TAG = "${IMAGE_TAG}"
  }
}

target "tinyproxy-registry" {
  contexts = {
    base = "target:tinyproxy-base"
  }
  context = "."
  dockerfile = "images/tinyproxy-registry/Dockerfile"
  tags = ["${REGISTRY}/tinyproxy-registry:${IMAGE_TAG}"]
  args = {
    IMAGE_TAG = "${IMAGE_TAG}"
  }
}

target "docker-dind" {
  context = "."
  dockerfile = "images/docker-dind/Dockerfile"
  tags = ["${REGISTRY}/docker-dind:${IMAGE_TAG}"]
  args = {
    IMAGE_TAG = "${IMAGE_TAG}"
  }
}

# Language-specific variants
target "devcontainer-dotnet" {
  contexts = {
    base = "target:devcontainer"
  }
  context = "."
  dockerfile = "images/devcontainer-dotnet/Dockerfile"
  tags = ["${REGISTRY}/devcontainer-dotnet:${IMAGE_TAG}"]
  args = {
    IMAGE_TAG = "${IMAGE_TAG}"
  }
}

target "devcontainer-golang" {
  contexts = {
    base = "target:devcontainer"
  }
  context = "."
  dockerfile = "images/devcontainer-golang/Dockerfile"
  tags = ["${REGISTRY}/devcontainer-golang:${IMAGE_TAG}"]
  args = {
    IMAGE_TAG = "${IMAGE_TAG}"
  }
}
```

### Docker Bake Usage

```bash
# Build all images
docker buildx bake all

# Build with custom tag
IMAGE_TAG=2.0.0 docker buildx bake all

# Build specific group
docker buildx bake proxy

# Build specific target
docker buildx bake devcontainer

# Build with custom registry
REGISTRY=myregistry.com/ai-sbx docker buildx bake all
```

## User Experience Improvements

### Rich Terminal Output

```python
# utils/console.py
from rich.console import Console
from rich.progress import Progress, TaskID
from rich.table import Table
from rich.panel import Panel
from typing import Optional

class AppConsole:
    """Centralized console management with Rich."""
    
    def __init__(self):
        self.console = Console()
    
    def print_header(self, title: str) -> None:
        """Print a styled header."""
        self.console.print(Panel(title, style="bold blue"))
    
    def print_success(self, message: str) -> None:
        """Print success message."""
        self.console.print(f"✓ {message}", style="bold green")
    
    def print_error(self, message: str) -> None:
        """Print error message."""
        self.console.print(f"✗ {message}", style="bold red")
    
    def print_warning(self, message: str) -> None:
        """Print warning message."""
        self.console.print(f"⚠ {message}", style="bold yellow")
    
    def create_progress(self, description: str) -> tuple[Progress, TaskID]:
        """Create progress bar for long operations."""
        progress = Progress()
        task = progress.add_task(description, total=100)
        return progress, task
    
    def print_worktree_table(self, worktrees: List[WorktreeConfig]) -> None:
        """Print formatted table of worktrees."""
        table = Table(title="Git Worktrees")
        table.add_column("Name", style="cyan")
        table.add_column("Branch", style="magenta")
        table.add_column("Description", style="green")
        table.add_column("Status", justify="center")
        
        for wt in worktrees:
            status = "✓ Active" if wt.is_active else "○ Inactive"
            table.add_row(wt.name, wt.branch, wt.description or "", status)
        
        self.console.print(table)
```

### Interactive Commands

```python
# Using questionary for interactive prompts
import questionary
from typing import List, Optional

async def select_worktree(worktrees: List[WorktreeConfig]) -> Optional[WorktreeConfig]:
    """Interactive worktree selection."""
    if not worktrees:
        console.print_error("No worktrees found")
        return None
    
    choices = [
        questionary.Choice(
            title=f"{wt.name} [{wt.branch}] - {wt.description or 'No description'}",
            value=wt
        )
        for wt in worktrees
    ]
    
    selected = await questionary.select(
        "Select a worktree:",
        choices=choices
    ).ask_async()
    
    return selected

async def confirm_removal(worktree_names: List[str]) -> bool:
    """Confirm worktree removal."""
    names = ", ".join(worktree_names)
    return await questionary.confirm(
        f"Are you sure you want to remove {len(worktree_names)} worktree(s): {names}?"
    ).ask_async()
```

## Error Handling and Logging

### Custom Exceptions

```python
# exceptions.py
class AISbxError(Exception):
    """Base exception for ai-sbx CLI."""
    pass

class WorktreeError(AISbxError):
    """Git worktree related errors."""
    pass

class DockerError(AISbxError):
    """Docker related errors."""
    pass

class SystemError(AISbxError):
    """System operation errors."""
    pass

class ConfigurationError(AISbxError):
    """Configuration validation errors."""
    pass
```

### Error Handling Strategy

```python
# cli.py
import logging
from rich.logging import RichHandler
from .exceptions import AISbxError

def setup_logging(verbose: bool = False) -> None:
    """Setup logging with Rich handler."""
    level = logging.DEBUG if verbose else logging.INFO
    
    logging.basicConfig(
        level=level,
        format="%(message)s",
        datefmt="[%X]",
        handlers=[RichHandler(rich_tracebacks=True)]
    )

async def safe_command_wrapper(func, *args, **kwargs):
    """Wrapper for safe command execution with error handling."""
    try:
        return await func(*args, **kwargs)
    except AISbxError as e:
        console.print_error(str(e))
        if logging.getLogger().level == logging.DEBUG:
            console.print_exception()
        return 1
    except KeyboardInterrupt:
        console.print_warning("Operation cancelled by user")
        return 130
    except Exception as e:
        console.print_error(f"Unexpected error: {e}")
        console.print_exception()
        return 1
```

## Testing Strategy

### Test Structure

```
tests/
├── __init__.py
├── conftest.py                 # Pytest fixtures
├── unit/
│   ├── __init__.py
│   ├── test_models.py         # Pydantic model tests
│   ├── test_services/
│   │   ├── test_git.py        # Git service tests
│   │   ├── test_docker.py     # Docker service tests
│   │   └── test_system.py     # System service tests
│   └── test_utils/
│       ├── test_console.py    # Console utility tests
│       └── test_paths.py      # Path utility tests
├── integration/
│   ├── __init__.py
│   ├── test_cli.py           # CLI integration tests
│   ├── test_worktree.py      # Worktree command tests
│   └── test_build.py         # Build command tests
└── fixtures/
    ├── sample_repo/          # Sample git repository
    └── docker_configs/       # Sample Docker configurations
```

### Testing Tools

- **pytest**: Test framework
- **pytest-asyncio**: Async test support  
- **pytest-mock**: Mocking support
- **testcontainers**: Docker integration tests
- **coverage**: Code coverage reporting

## Migration Strategy

### Phase 1: Parallel Implementation (v2.0.0)
- Implement Python CLI alongside existing bash scripts
- Both systems coexist
- New CLI is opt-in: users can use `ai-sbx` or continue with bash scripts
- Full feature parity with existing bash implementation

### Phase 2: Deprecation Period (v2.1.0)
- Mark bash scripts as deprecated with warnings
- Update documentation to recommend Python CLI
- Add migration guide
- Continue maintaining both systems

### Phase 3: Full Migration (v3.0.0)
- Remove bash scripts entirely
- Python CLI becomes the only interface
- Breaking changes allowed for cleanup
- Fresh start with modern architecture

### Backward Compatibility

During Phases 1-2, maintain compatibility by:
- Keeping same command semantics where possible
- Supporting same configuration files
- Preserving same directory structures
- Maintaining same exit codes and error messages

## Configuration Management

### Configuration File Hierarchy

1. **System-wide**: `/usr/local/share/ai-agents-sandbox/config.toml`
2. **User-global**: `~/.config/ai-sbx/config.toml`
3. **Project-local**: `.devcontainer/ai-sbx.toml`
4. **Environment variables**: `AI_SBX_*`
5. **Command-line arguments**: Override everything

### Example Configuration

```toml
# .devcontainer/ai-sbx.toml
[project]
name = "my-awesome-project"
preferred_ide = "pycharm"
upstream_proxy = "socks5://localhost:8080"

[worktree]
auto_initialize = true
template_path = ".devcontainer/worktree-template"

[docker]
registry = "my-registry.com"
build_parallel = true
cache_from = ["my-registry.com/cache:latest"]

[notifications]
enabled = true
desktop_alerts = true
urgency_mapping = { error = "critical", complete = "low" }

[domains]
whitelist = [
    "api.mycompany.com",
    "cdn.mycompany.com",
    "internal.registry.com"
]
```

## Performance Considerations

### Async Operations

```python
# Parallel worktree operations
async def remove_multiple_worktrees(names: List[str]) -> None:
    """Remove multiple worktrees in parallel."""
    tasks = [git_service.remove_worktree(name) for name in names]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    
    for name, result in zip(names, results):
        if isinstance(result, Exception):
            console.print_error(f"Failed to remove {name}: {result}")
        else:
            console.print_success(f"Removed worktree: {name}")

# Parallel Docker builds
async def build_images_parallel(configs: List[DockerImageConfig]) -> None:
    """Build images respecting dependency order."""
    dependency_graph = create_dependency_graph(configs)
    
    for level in dependency_graph.topological_levels():
        level_tasks = [docker_service.build_image(config) for config in level]
        await asyncio.gather(*level_tasks)
```

### Caching Strategy

- **Git operations**: Cache worktree list between commands
- **Docker images**: Leverage BuildKit cache mounts
- **Configuration**: Cache parsed configs with file modification checks
- **IDE detection**: Cache IDE installation paths

## Deployment and Installation

### Package Distribution

```toml
# pyproject.toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "ai-sbx"
version = "2.0.0"
description = "AI Agents Sandbox CLI"
readme = "README.md"
license = "MIT"
requires-python = ">=3.11"
authors = [
    {name = "AI Agents Sandbox Team", email = "team@ai-agents-sandbox.dev"},
]
keywords = ["cli", "devcontainer", "docker", "development", "ai"]
classifiers = [
    "Development Status :: 4 - Beta",
    "Environment :: Console",
    "Intended Audience :: Developers",
    "License :: OSI Approved :: MIT License",
    "Operating System :: OS Independent",
    "Programming Language :: Python :: 3",
    "Programming Language :: Python :: 3.11",
    "Programming Language :: Python :: 3.12",
    "Topic :: Software Development :: Tools",
    "Topic :: System :: Systems Administration",
]

dependencies = [
    "cyclopts>=2.9.0",
    "pydantic>=2.5.0",
    "rich>=13.7.0",
    "questionary>=2.0.0",
    "gitpython>=3.1.0",
    "docker>=7.0.0",
    "pyyaml>=6.0.0",
    "asyncio-subprocess>=0.1.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=7.0.0",
    "pytest-asyncio>=0.21.0",
    "pytest-mock>=3.10.0",
    "pytest-cov>=4.0.0",
    "testcontainers>=3.7.0",
    "ruff>=0.1.0",
    "mypy>=1.0.0",
    "pre-commit>=3.0.0",
]

[project.urls]
Homepage = "https://github.com/alexsteeel/ai-agents-sandbox"
Documentation = "https://ai-agents-sandbox.readthedocs.io"
Repository = "https://github.com/alexsteeel/ai-agents-sandbox"
"Bug Tracker" = "https://github.com/alexsteeel/ai-agents-sandbox/issues"

[project.scripts]
ai-sbx = "ai_sbx.cli:main"

[tool.hatch.build.targets.wheel]
packages = ["src/ai_sbx"]

[tool.hatch.version]
path = "src/ai_sbx/__init__.py"
```

### Installation Methods

1. **From Source**: `uv pip install -e .`
2. **System Package**: Future deb/rpm packages
3. **Container**: Include in devcontainer base image
4. **Standalone Binary**: Future PyInstaller builds

## Future Enhancements

### Plugin Architecture

```python
# plugins/interface.py
from abc import ABC, abstractmethod
from typing import Any, Dict

class AISbxPlugin(ABC):
    """Plugin interface for ai-sbx extensions."""
    
    @property
    @abstractmethod
    def name(self) -> str:
        """Plugin name."""
        pass
    
    @property
    @abstractmethod
    def version(self) -> str:
        """Plugin version."""
        pass
    
    @abstractmethod
    def register_commands(self, app: Any) -> None:
        """Register plugin commands with the CLI app."""
        pass
    
    @abstractmethod
    def initialize(self, config: Dict[str, Any]) -> None:
        """Initialize plugin with configuration."""
        pass
```

### Telemetry and Analytics

- **Usage metrics**: Command frequency, success rates
- **Performance metrics**: Command execution times
- **Error reporting**: Structured error collection
- **Privacy-first**: All telemetry opt-in with clear controls

### IDE Integration Improvements

- **VS Code extension**: Direct integration with CLI
- **PyCharm plugin**: Enhanced devcontainer support
- **Language servers**: Better IDE support for configuration files
- **Debugger integration**: Debug containers from IDEs

## Conclusion

This design provides a comprehensive modernization of the AI Agents Sandbox CLI while maintaining backward compatibility and improving the developer experience. The use of modern Python tooling, type safety, and declarative configuration makes the system more maintainable and extensible for future development.

The migration strategy ensures users can adopt the new system at their own pace while benefiting from immediate improvements in usability and reliability.