"""Pytest configuration and fixtures."""

import pytest
from pathlib import Path
from unittest.mock import Mock

from ai_sbx.utils.console import AppConsole


@pytest.fixture
def mock_console():
    """Mock console for testing."""
    return Mock(spec=AppConsole)


@pytest.fixture
def temp_project_dir(tmp_path):
    """Create a temporary project directory with git repo."""
    project_dir = tmp_path / "test-project"
    project_dir.mkdir()
    
    # Initialize git repo
    git_dir = project_dir / ".git"
    git_dir.mkdir()
    
    # Create .devcontainer directory
    devcontainer_dir = project_dir / ".devcontainer"
    devcontainer_dir.mkdir()
    
    return project_dir


@pytest.fixture
def mock_docker_client():
    """Mock Docker client for testing."""
    mock_client = Mock()
    mock_client.ping.return_value = True
    mock_client.images.list.return_value = []
    mock_client.images.get.side_effect = Exception("Image not found")
    return mock_client


@pytest.fixture
def mock_git_repo():
    """Mock git repository for testing."""
    mock_repo = Mock()
    mock_repo.working_dir = "/tmp/test-repo"
    mock_repo.heads = {}
    return mock_repo