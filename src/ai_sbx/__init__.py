"""AI Agents Sandbox CLI - Modern Python replacement for bash scripts."""

__version__ = "2.0.0"
__author__ = "AI Agents Sandbox Team"
__email__ = "team@ai-agents-sandbox.dev"

# Re-export commonly used exceptions
from .exceptions import (
    AISbxError,
    ConfigurationError,
    DockerError,
    SystemError,
    WorktreeError,
)

__all__ = [
    "AISbxError",
    "ConfigurationError",
    "DockerError",
    "SystemError",
    "WorktreeError",
    "__author__",
    "__email__",
    "__version__",
]
