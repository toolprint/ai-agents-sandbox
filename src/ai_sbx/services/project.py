"""Project initialization and management service."""

from __future__ import annotations

import grp
import logging
import os
import pwd
import shutil
import stat
from pathlib import Path
from typing import Any

import git

from ..exceptions import AISbxError
from ..models.project import (
    GroupConfig,
    ProjectConfig,
    ProjectInitRequest,
    ProjectInitResults,
    ToolRequirement,
)
from ..utils.paths import get_ai_sbx_data_dir
from ..utils.shell import run_command_async

logger = logging.getLogger(__name__)


class ProjectError(AISbxError):
    """Project-related errors."""

    def __init__(
        self, 
        message: str,
        project_path: str | None = None,
        **details: Any
    ):
        super().__init__(message, **details)
        self.project_path = project_path


class ProjectService:
    """Service for project initialization and management."""

    def __init__(self):
        """Initialize project service."""
        self.default_tools = self._get_default_tools()

    def _get_default_tools(self) -> list[ToolRequirement]:
        """Get list of default tools to check."""
        return [
            ToolRequirement(
                name="git",
                command="git --version",
                install_instructions="Install Git from https://git-scm.com/",
                required=True,
                version_command="git --version",
                minimum_version="2.0.0",
            ),
            ToolRequirement(
                name="docker",
                command="docker --version",
                install_instructions="Install Docker from https://docker.com/",
                required=True,
                version_command="docker --version",
            ),
            ToolRequirement(
                name="docker-compose",
                command="docker compose version",
                install_instructions="Docker Compose is included with Docker Desktop",
                required=True,
                version_command="docker compose version",
            ),
            ToolRequirement(
                name="yq",
                command="yq --version",
                install_instructions="Install yq: https://github.com/mikefarah/yq/",
                required=False,
                version_command="yq --version",
            ),
        ]

    async def initialize_project(
        self, request: ProjectInitRequest
    ) -> ProjectInitResults:
        """Initialize a project with AI-SBX configuration."""
        project_path = request.get_project_path()
        results = ProjectInitResults(
            project=ProjectConfig(
                name=request.custom_project_name or project_path.name,
                path=project_path,
            )
        )

        logger.info(f"Initializing project: {project_path}")

        try:
            # Check if project already has configuration
            if not request.force and self._has_existing_config(project_path):
                results.add_warning("Project already has AI-SBX configuration. Use --force to overwrite.")
                return results

            # Detect if this is a git worktree
            await self._detect_git_info(results.project)
            
            # Setup project directory structure
            await self._setup_project_structure(results)
            
            # Check tools (unless skipped)
            if not request.skip_tools:
                await self._check_tools(results)
                
            # Configure groups (unless skipped)
            if not request.skip_groups:
                await self._configure_groups(results)
                
            # Start docker registry proxy (unless skipped)
            if not request.skip_docker_proxy:
                await self._setup_docker_registry_proxy(results)
                
            # Generate environment files
            await self._generate_environment_files(results)
            
            # Set project metadata
            results.project.update_last_modified()
            
            logger.info(f"Project initialization completed: {project_path}")
            
        except Exception as e:
            results.add_error(f"Project initialization failed: {e}")
            logger.error(f"Project initialization failed: {e}", exc_info=True)

        return results

    def _has_existing_config(self, project_path: Path) -> bool:
        """Check if project already has AI-SBX configuration."""
        devcontainer_path = project_path / ".devcontainer"
        env_file = devcontainer_path / ".env"
        
        return env_file.exists() and "PROJECT_NAME" in env_file.read_text()

    async def _detect_git_info(self, project: ProjectConfig) -> None:
        """Detect git repository and worktree information."""
        try:
            repo = git.Repo(project.path)
            
            # Check if this is a worktree
            result = await run_command_async(
                ["git", "worktree", "list", "--porcelain"],
                cwd=project.path
            )
            
            if result.success:
                lines = result.stdout.strip().split("\n")
                current_path = str(project.path)
                
                for i, line in enumerate(lines):
                    if line.startswith("worktree ") and current_path in line:
                        # This is a worktree, find the main repository
                        project.is_git_worktree = True
                        
                        # Look for the main worktree (the one that's bare or is the original repo)
                        for j, other_line in enumerate(lines):
                            if other_line.startswith("worktree "):
                                worktree_path = other_line[9:]  # Remove "worktree " prefix
                                # Check if this is the main repository
                                if j == 0 or "bare" in lines[j+1:j+5]:  
                                    project.parent_repo = Path(worktree_path)
                                    break
                        break
                        
            logger.debug(f"Git info - Worktree: {project.is_git_worktree}, Parent: {project.parent_repo}")
            
        except Exception as e:
            logger.debug(f"Could not detect git info: {e}")

    async def _setup_project_structure(self, results: ProjectInitResults) -> None:
        """Setup project directory structure."""
        project = results.project
        
        # Create .devcontainer directory
        devcontainer_dir = project.devcontainer_path
        devcontainer_dir.mkdir(exist_ok=True)
        results.add_created_file(devcontainer_dir)
        
        # Create .ai_agents_sandbox directories
        ai_sbx_dir = project.path / ".ai_agents_sandbox"
        for subdir in ["logs", "notifications", "projects"]:
            subdir_path = ai_sbx_dir / subdir
            subdir_path.mkdir(parents=True, exist_ok=True)
            results.add_created_file(subdir_path)
        
        # Create tasks directory for worktree task organization
        tasks_dir = project.path / "tasks"
        tasks_dir.mkdir(exist_ok=True)
        results.add_created_file(tasks_dir)
        
        logger.debug(f"Created project structure for: {project.path}")

    async def _check_tools(self, results: ProjectInitResults) -> None:
        """Check for required tools."""
        logger.info("Checking required tools...")
        
        for tool in self.default_tools:
            try:
                result = await run_command_async([tool.command], shell=True)
                
                tool_result = {
                    "name": tool.name,
                    "required": tool.required,
                    "available": result.success,
                    "version": None,
                    "error": None,
                }
                
                if result.success:
                    # Try to get version if available
                    if tool.version_command:
                        try:
                            version_result = await run_command_async([tool.version_command], shell=True)
                            if version_result.success:
                                tool_result["version"] = version_result.stdout.strip()
                        except Exception:
                            pass
                            
                    logger.debug(f"Tool {tool.name}: Available")
                else:
                    tool_result["error"] = result.stderr or "Command not found"
                    
                    if tool.required:
                        results.add_error(f"Required tool '{tool.name}' not found. {tool.install_instructions}")
                    else:
                        results.add_warning(f"Optional tool '{tool.name}' not found. {tool.install_instructions}")
                        
                    logger.warning(f"Tool {tool.name}: Not available")
                
                results.tools_checked.append(tool_result)
                
            except Exception as e:
                error_msg = f"Failed to check tool '{tool.name}': {e}"
                results.add_error(error_msg)
                logger.error(error_msg)

    async def _configure_groups(self, results: ProjectInitResults) -> None:
        """Configure group permissions for collaboration."""
        try:
            # Skip group configuration on non-Unix systems
            if os.name != 'posix':
                results.add_warning("Group configuration skipped on non-Unix system")
                return
                
            group_config = GroupConfig()
            current_user_id = os.getuid()
            
            # Check if group exists
            try:
                existing_group = grp.getgrnam(group_config.group_name)
                logger.debug(f"Group {group_config.group_name} already exists with GID {existing_group.gr_gid}")
            except KeyError:
                # Group doesn't exist, try to create it (requires sudo)
                try:
                    result = await run_command_async([
                        "sudo", "groupadd", 
                        "-g", str(group_config.group_id),
                        group_config.group_name
                    ])
                    
                    if result.success:
                        logger.info(f"Created group: {group_config.group_name} (GID: {group_config.group_id})")
                    else:
                        results.add_warning(f"Could not create group {group_config.group_name}: {result.stderr}")
                        return
                        
                except Exception as e:
                    results.add_warning(f"Could not create group {group_config.group_name}: {e}")
                    return
            
            # Add current user to group
            try:
                current_user = pwd.getpwuid(current_user_id).pw_name
                result = await run_command_async([
                    "sudo", "usermod", "-a", "-G", group_config.group_name, current_user
                ])
                
                if result.success:
                    logger.info(f"Added user {current_user} to group {group_config.group_name}")
                else:
                    results.add_warning(f"Could not add user to group: {result.stderr}")
                    
            except Exception as e:
                results.add_warning(f"Could not add user to group: {e}")
                
            # Set group permissions on project directory
            try:
                project_path = results.project.path
                
                # Set group ownership and permissions
                result = await run_command_async([
                    "sudo", "chgrp", "-R", group_config.group_name, str(project_path)
                ])
                
                if result.success:
                    # Set group write permissions
                    await run_command_async([
                        "sudo", "chmod", "-R", "g+w", str(project_path)
                    ])
                    
                    # Set setgid bit on directories
                    await run_command_async([
                        "find", str(project_path), "-type", "d", "-exec", 
                        "sudo", "chmod", "g+s", "{}", "+"
                    ])
                    
                    results.groups_configured = True
                    results.project.group_permissions_configured = True
                    logger.info(f"Configured group permissions for: {project_path}")
                    
                else:
                    results.add_warning(f"Could not set group permissions: {result.stderr}")
                    
            except Exception as e:
                results.add_warning(f"Could not configure group permissions: {e}")
                
        except Exception as e:
            results.add_warning(f"Group configuration failed: {e}")
            logger.error(f"Group configuration failed: {e}")

    async def _setup_docker_registry_proxy(self, results: ProjectInitResults) -> None:
        """Setup and start docker registry proxy."""
        try:
            # Check if docker-registry-proxy is available
            proxy_compose_file = Path.home() / ".ai_agents_sandbox" / "host" / "docker-proxy" / "docker-compose.yaml"
            
            if not proxy_compose_file.exists():
                # Look for the proxy in the AI-SBX installation
                ai_sbx_dir = get_ai_sbx_data_dir()
                alt_proxy_file = ai_sbx_dir / "docker-proxy" / "docker-compose.yaml"
                
                if alt_proxy_file.exists():
                    proxy_compose_file = alt_proxy_file
                else:
                    results.add_warning("Docker registry proxy configuration not found")
                    return
            
            # Start the proxy
            result = await run_command_async([
                "docker", "compose", "-f", str(proxy_compose_file), "up", "-d"
            ])
            
            if result.success:
                results.docker_proxy_started = True
                results.project.docker_registry_proxy_enabled = True
                logger.info("Started docker registry proxy")
            else:
                results.add_warning(f"Could not start docker registry proxy: {result.stderr}")
                
        except Exception as e:
            results.add_warning(f"Docker registry proxy setup failed: {e}")
            logger.error(f"Docker registry proxy setup failed: {e}")

    async def _generate_environment_files(self, results: ProjectInitResults) -> None:
        """Generate .env and .user.env files."""
        project = results.project
        
        # Generate .env file
        env_content = self._generate_env_content(project)
        env_file = project.env_file_path
        
        if not env_file.exists() or env_file.read_text() != env_content:
            env_file.write_text(env_content)
            results.add_created_file(env_file)
            logger.debug(f"Generated .env file: {env_file}")
            
        # Generate .user.env template if it doesn't exist
        user_env_file = project.user_env_file_path
        if not user_env_file.exists():
            user_env_content = self._generate_user_env_template()
            user_env_file.write_text(user_env_content)
            results.add_created_file(user_env_file)
            logger.debug(f"Generated .user.env template: {user_env_file}")
            
        # Add .user.env to .gitignore if needed
        await self._update_gitignore(results)

    def _generate_env_content(self, project: ProjectConfig) -> str:
        """Generate content for .env file."""
        lines = [
            "# AI Agents Sandbox Project Configuration",
            "# Auto-generated by ai-sbx init",
            "",
            f"PROJECT_NAME={project.name}",
            f"PROJECT_DIR={project.path}",
            f"COMPOSE_PROJECT_NAME={project.compose_project_name}",
            "",
        ]
        
        # Add git worktree information if applicable
        if project.is_git_worktree and project.parent_repo:
            lines.extend([
                "# Git Worktree Configuration",
                f"IS_GIT_WORKTREE=true",
                f"PARENT_REPO={project.parent_repo}",
                "",
            ])
            
        # Add any custom environment variables
        for key, value in project.environment.items():
            lines.append(f"{key}={value}")
            
        return "\n".join(lines) + "\n"

    def _generate_user_env_template(self) -> str:
        """Generate template content for .user.env file."""
        return """# User-specific settings (gitignored)
# This file contains personal preferences and settings

# Preferred IDE for task worktrees (vscode, devcontainer, pycharm, rider, goland)
# PREFERRED_IDE=pycharm

# Optional: Additional whitelisted domains for your workflow  
# USER_WHITELIST_DOMAINS=api.myproject.com,cdn.myproject.com

# Optional: Upstream proxy for corporate environments
# UPSTREAM_PROXY=socks5://host.gateway:1080
# UPSTREAM_PROXY=http://proxy.example.com:3128

# Optional: Domains that bypass the upstream proxy
# NO_UPSTREAM=github.com,gitlab.com,bitbucket.org
"""

    async def _update_gitignore(self, results: ProjectInitResults) -> None:
        """Update .gitignore to include user-specific files."""
        project = results.project
        gitignore_file = project.path / ".gitignore"
        
        gitignore_entries = [
            "# AI Agents Sandbox",
            ".ai_agents_sandbox/",
            ".devcontainer/.env.local",
            ".devcontainer/.user.env",
            ".devcontainer/secure.init.sh",
            "*.log",
            "*.tmp",
        ]
        
        if gitignore_file.exists():
            existing_content = gitignore_file.read_text()
        else:
            existing_content = ""
            
        # Add missing entries
        new_entries = []
        for entry in gitignore_entries:
            if entry not in existing_content:
                new_entries.append(entry)
                
        if new_entries:
            if existing_content and not existing_content.endswith("\n"):
                existing_content += "\n"
                
            new_content = existing_content + "\n" + "\n".join(new_entries) + "\n"
            gitignore_file.write_text(new_content)
            
            if gitignore_file in results.created_files:
                results.add_modified_file(gitignore_file)
            else:
                results.add_modified_file(gitignore_file)
                
            logger.debug(f"Updated .gitignore with {len(new_entries)} entries")

    async def get_project_config(self, project_path: Path | None = None) -> ProjectConfig | None:
        """Get project configuration from .env file."""
        if project_path is None:
            project_path = Path.cwd()
            
        env_file = project_path / ".devcontainer" / ".env"
        if not env_file.exists():
            return None
            
        try:
            env_content = env_file.read_text()
            project_name = None
            project_dir = None
            environment = {}
            
            for line in env_content.split("\n"):
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                    
                if "=" in line:
                    key, value = line.split("=", 1)
                    if key == "PROJECT_NAME":
                        project_name = value
                    elif key == "PROJECT_DIR":
                        project_dir = Path(value)
                    else:
                        environment[key] = value
                        
            if project_name:
                config = ProjectConfig(
                    name=project_name,
                    path=project_dir or project_path,
                    environment=environment,
                )
                
                # Detect git worktree info
                await self._detect_git_info(config)
                return config
                
        except Exception as e:
            logger.error(f"Failed to load project config: {e}")
            
        return None

    async def update_project_config(
        self, project_path: Path, updates: dict[str, Any]
    ) -> bool:
        """Update project configuration."""
        try:
            config = await self.get_project_config(project_path)
            if not config:
                return False
                
            # Apply updates
            for key, value in updates.items():
                if hasattr(config, key):
                    setattr(config, key, value)
                else:
                    config.environment[key] = str(value)
                    
            config.update_last_modified()
            
            # Regenerate .env file
            env_content = self._generate_env_content(config)
            env_file = config.env_file_path
            env_file.write_text(env_content)
            
            logger.info(f"Updated project configuration: {project_path}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to update project config: {e}")
            return False