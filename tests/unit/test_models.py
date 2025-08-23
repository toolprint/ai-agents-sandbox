"""Test Pydantic models."""

import pytest
from datetime import datetime
from pathlib import Path

from ai_sbx.models.config import ProjectConfig, IDEType, UserConfig
from ai_sbx.models.worktree import WorktreeConfig, WorktreeCreateRequest, WorktreeStatus
from ai_sbx.models.docker import DockerTarget, DockerTargetType


def test_project_config_validation():
    """Test ProjectConfig validation."""
    config = ProjectConfig(
        project_name="test-project",
        project_dir=Path("/tmp/test"),
        compose_project_name="test-project-123",
    )
    
    assert config.project_name == "test-project"
    assert config.compose_project_name == "testproject123"  # Sanitized


def test_project_config_invalid_compose_name():
    """Test ProjectConfig with invalid compose name."""
    with pytest.raises(ValueError):
        ProjectConfig(
            project_name="test",
            project_dir=Path("/tmp/test"),
            compose_project_name="---",  # Would be empty after sanitization
        )


def test_worktree_config():
    """Test WorktreeConfig model."""
    worktree = WorktreeConfig(
        name="test-worktree",
        path=Path("/tmp/test-worktree"),
        branch="feature/test",
        description="Test worktree",
    )
    
    assert worktree.name == "test-worktree"
    assert worktree.is_active
    assert not worktree.has_changes
    assert worktree.display_name == "test-worktree - Test worktree"


def test_worktree_create_request_branch_generation():
    """Test WorktreeCreateRequest branch name generation."""
    request = WorktreeCreateRequest(
        description="Implement user authentication system"
    )
    
    branch_name = request.generate_branch_name()
    assert branch_name == "implement-user-authentication-system"
    
    worktree_name = request.generate_worktree_name()
    assert worktree_name == "worktree-implement-user-authentication-system"


def test_docker_target_validation():
    """Test DockerTarget validation."""
    # This will fail in real usage because paths don't exist,
    # but we can test the structure
    with pytest.raises(ValueError, match="Path does not exist"):
        DockerTarget(
            name="test-target",
            context=Path("/nonexistent"),
            dockerfile=Path("/nonexistent/Dockerfile"),
        )


def test_user_config_defaults():
    """Test UserConfig with defaults."""
    config = UserConfig()
    
    assert config.preferred_ide == IDEType.VSCODE
    assert config.docker_build_parallel is True
    assert config.shell_completions is True