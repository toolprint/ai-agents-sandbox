# AI-SBX Python CLI

CLI for AI Agents Sandbox

## Features

- **Type Safety**: Full type hints with Pydantic v2 validation
- **Rich UI**: Beautiful terminal output with progress bars and tables
- **Async Operations**: Parallel execution for better performance
- **Comprehensive Logging**: Console and file logging with Rich formatting
- **Error Handling**: Structured error handling with custom exceptions
- **Docker Integration**: Built-in Docker operations with docker-bake support
- **Git Worktrees**: Advanced worktree management with IDE integration
- **Cross-Platform**: Works on Linux, macOS, and Windows

## Architecture

### Project Structure

```
src/ai_sbx/
├── __init__.py          # Package metadata
├── cli.py              # Main CLI with cyclopts
├── exceptions.py       # Custom exceptions
├── commands/           # Command implementations
│   ├── worktree.py    # Git worktree management
│   ├── init.py        # Project initialization
│   ├── notify.py      # Notification watcher
│   ├── build.py       # Docker image building
│   └── install.py     # System installation
├── models/             # Pydantic data models
│   ├── config.py      # Configuration models
│   ├── worktree.py    # Worktree data models
│   └── docker.py      # Docker-related models
├── services/           # Business logic services
│   ├── docker.py      # Docker operations
│   ├── git.py         # Git operations
│   ├── system.py      # System operations
│   └── ide.py         # IDE detection and launching
└── utils/              # Utility modules
    ├── console.py     # Rich console output
    ├── paths.py       # Path utilities
    ├── shell.py       # Shell command execution
    └── async_utils.py # Async utilities
```

### Technology Stack

- **CLI Framework**: cyclopts 2.9+ (modern alternative to click/argparse)
- **Data Validation**: Pydantic v2.5+ (runtime type checking)
- **Terminal UI**: Rich 13.7+ (beautiful terminal output)
- **Interactive Prompts**: questionary 2.0+ (user-friendly prompts)
- **Docker Integration**: docker-py 7.0+ (Docker API client)
- **Git Integration**: GitPython 3.1+ (Git repository operations)
- **File Watching**: watchfiles 0.21+ (efficient file monitoring)
- **Build System**: hatchling (modern Python packaging)
- **Code Quality**: ruff (fast Python linter and formatter)

## Commands

### Worktree Management

```bash
# Create new worktree
ai-sbx worktree create "implement user authentication"

# Interactive worktree connection
ai-sbx worktree connect

# List all worktrees with status
ai-sbx worktree list

# Remove worktrees (interactive)
ai-sbx worktree remove --interactive
```

### Project Initialization

```bash
# Initialize current directory
ai-sbx init

# Initialize specific directory
ai-sbx init /path/to/project

# Force overwrite existing config
ai-sbx init --force
```

### Docker Image Building

```bash
# Build all images
ai-sbx build

# Build specific targets
ai-sbx build devcontainer tinyproxy

# Force rebuild with verification
ai-sbx build --force --verify

# Use custom registry and tag
ai-sbx build --registry myregistry.com --tag v2.0.0
```

### System Installation

```bash
# Full system installation
ai-sbx install

# Skip Docker build
ai-sbx install --skip-build

# Skip script installation
ai-sbx install --skip-scripts
```

### Notification Watcher

```bash
# Start notification watcher
ai-sbx notify

# Custom watch interval
ai-sbx notify --interval 0.5
```

## Configuration

The CLI supports hierarchical configuration:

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
    "cdn.mycompany.com"
]
```

## Development

### Setup

```bash
# Install in development mode
pip install -e .

# Install with development dependencies
pip install -e .[dev]

# Install using uv (recommended)
uv pip install -e .[dev]
```

### Testing

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=ai_sbx --cov-report=html

# Run specific test types
pytest tests/unit/
pytest tests/integration/
```

### Code Quality

```bash
# Format code
ruff format

# Lint code
ruff check

# Type checking
mypy src/ai_sbx

# All checks
ruff check && ruff format --check && mypy src/ai_sbx
```

### Building

```bash
# Build package
python -m build

# Build wheel only
python -m build --wheel
```

## Migration from Bash Scripts

The Python CLI maintains full backward compatibility with existing bash scripts during the transition period:

### Phase 1: Parallel Implementation (v2.0.0)
- Both bash and Python CLIs coexist
- Users can choose which to use
- Full feature parity maintained

### Phase 2: Deprecation Period (v2.1.0)
- Bash scripts marked as deprecated
- Documentation updated to recommend Python CLI
- Migration guide provided

### Phase 3: Full Migration (v3.0.0)
- Bash scripts removed entirely
- Python CLI becomes the only interface
- Clean architecture with modern patterns

### Command Mapping

| Bash Script | Python Command |
|-------------|----------------|
| `ai-sbx-create-task-worktree` | `ai-sbx worktree create` |
| `ai-sbx-connect-task-worktree` | `ai-sbx worktree connect` |
| `ai-sbx-remove-task-worktree` | `ai-sbx worktree remove` |
| `ai-sbx-init-project` | `ai-sbx init` |
| `ai-sbx-notify-watch` | `ai-sbx notify` |
| `./images/build.sh` | `ai-sbx build` |
| `./install.sh` | `ai-sbx install` |

## Logging and Debugging

The CLI provides comprehensive logging:

- **Console Output**: Rich formatting with colors and progress bars
- **File Logging**: Detailed logs saved to `~/.local/share/ai-sbx/logs/`
- **Structured Errors**: Custom exceptions with context information
- **Debug Mode**: Enable with `--verbose` flag

### Log Files

- `ai-sbx.log`: Main application log
- `docker-build.log`: Docker build operations
- `git-operations.log`: Git worktree operations

## Performance

The Python CLI is designed for performance:

- **Async Operations**: Parallel execution where possible
- **Caching**: Git operations and Docker image checks cached
- **Efficient File Watching**: Uses native file system events
- **Minimal Dependencies**: Only essential packages included

## Security

Security features maintained from the bash implementation:

- **Non-root Execution**: Runs as regular user
- **Proxy Integration**: Respects network isolation
- **Input Validation**: Pydantic models validate all inputs
- **Safe Defaults**: Secure configuration defaults

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make changes with tests
4. Ensure code quality checks pass
5. Submit a pull request

### Code Style

- Follow PEP 8 and modern Python practices
- Use type hints throughout
- Write comprehensive docstrings
- Add tests for new functionality
- Maintain backward compatibility

## License

MIT License - see LICENSE file for details.
