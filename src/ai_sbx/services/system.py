"""System operations service."""

from __future__ import annotations

import grp
import os
import platform
import pwd
import shutil
import stat
from pathlib import Path
from typing import Any

from ..exceptions import SystemError
from ..models.config import ProjectConfig
from ..models.project import GroupConfig, ToolRequirement
from ..utils.console import console
from ..utils.paths import (
    ensure_directory,
    find_project_root,
    get_ai_sbx_config_dir,
    get_ai_sbx_data_dir,
)
from ..utils.shell import run_command, run_command_async, which


class SystemService:
    """System operations service for installation and configuration."""

    def __init__(self) -> None:
        """Initialize system service."""
        # Use user-local directories instead of system-wide
        self.user_bin_dir = Path.home() / ".local" / "bin"
        self.user_share_dir = Path.home() / ".local" / "share" / "ai-agents-sandbox"
        self.user_config_dir = get_ai_sbx_config_dir()
        self.user_data_dir = get_ai_sbx_data_dir()

    async def install_system_commands(
        self,
        source_dir: Path,
        skip_existing: bool = True,
    ) -> dict[str, bool]:
        """Install system-wide commands from source directory."""
        console.print_header("Installing System Commands")

        # Ensure user directories exist
        ensure_directory(self.user_bin_dir)
        ensure_directory(self.user_share_dir)

        results = {}

        # Create Python wrapper for ai-sbx command
        ai_sbx_wrapper = self._create_python_wrapper(source_dir)
        target_file = self.user_bin_dir / "ai-sbx"

        try:
            if target_file.exists() and skip_existing:
                console.print_info("Command ai-sbx already exists, skipping")
                results["ai-sbx"] = True
            else:
                # Write Python wrapper
                target_file.write_text(ai_sbx_wrapper)
                target_file.chmod(target_file.stat().st_mode | stat.S_IEXEC)
                console.print_success("Installed ai-sbx Python wrapper")
                results["ai-sbx"] = True

        except Exception as e:
            console.print_error(f"Failed to install ai-sbx: {e}")
            results["ai-sbx"] = False

        return results

    async def install_shell_completions(
        self,
        source_dir: Path,
        shell: str = "bash",
    ) -> bool:
        """Install shell completions."""
        console.print_step(f"Installing {shell} completions")

        completions_dir = source_dir / "host" / "completions"
        if not completions_dir.exists():
            console.print_warning("Completions directory not found")
            return False

        try:
            if shell == "bash":
                # Install to user-local bash completions directory
                user_completions_dir = Path.home() / ".local/share/bash-completion/completions"
                ensure_directory(user_completions_dir)

                source_file = completions_dir / "ai-sbx.bash"
                target_file = user_completions_dir / "ai-sbx"

                if source_file.exists():
                    shutil.copy2(source_file, target_file)
                    console.print_success("Installed bash completions")
                    return True

            elif shell == "zsh":
                # Install to user-local zsh completions directory
                user_completions_dir = Path.home() / ".local/share/zsh/site-functions"
                ensure_directory(user_completions_dir)

                source_file = completions_dir / "_ai-sbx"
                target_file = user_completions_dir / "_ai-sbx"

                if source_file.exists():
                    shutil.copy2(source_file, target_file)
                    console.print_success("Installed zsh completions")
                    return True

            console.print_warning(f"Unsupported shell: {shell}")
            return False

        except Exception as e:
            console.print_error(f"Failed to install {shell} completions: {e}")
            return False

    async def install_templates(self, source_dir: Path, config_service) -> bool:
        """Install Docker Compose templates and update configuration."""
        console.print_step("Installing Docker Compose templates")
        
        try:
            # Load current config
            global_config = config_service.get_global_config()
            
            # Detect OS if not already stored
            if global_config.detected_os == "unknown":
                global_config.detected_os = platform.system()  # Darwin, Linux, Windows
                global_config.detected_arch = platform.machine()  # arm64, x86_64, etc
                console.print_info(f"Detected OS: {global_config.detected_os}")
                console.print_info(f"Detected Architecture: {global_config.detected_arch}")
            
            # Use configured templates directory or default
            templates_dir = global_config.templates_dir
            
            # Ensure directory exists
            templates_dir.mkdir(parents=True, exist_ok=True)
            console.print_info(f"Templates directory: {templates_dir}")
            
            # Copy templates from source
            template_source = source_dir / "host" / "templates"
            if not template_source.exists():
                console.print_error(f"Template source not found: {template_source}")
                return False
            
            # Copy all template files
            copied_files = []
            for template_file in template_source.glob("*"):
                if template_file.is_file():
                    dest_file = templates_dir / template_file.name
                    shutil.copy2(template_file, dest_file)
                    copied_files.append(template_file.name)
                    console.print_info(f"  ✓ {template_file.name}")
            
            if not copied_files:
                console.print_warning("No template files found to copy")
                return False
            
            # Update configuration
            global_config.templates_installed = True
            global_config.templates_version = "2.0.0"  # TODO: read from version file
            
            # Save updated config
            config_service.save_global_config(global_config)
            
            console.print_success(f"Installed {len(copied_files)} template files")
            return True
            
        except Exception as e:
            console.print_error(f"Failed to install templates: {e}")
            return False

    async def create_project_config(
        self,
        project_path: Path,
        force: bool = False,
    ) -> ProjectConfig:
        """Create project configuration and environment files."""
        console.print_header("Initializing Project", f"Path: {project_path}")

        # Ensure project directory exists
        ensure_directory(project_path)

        # Create .devcontainer directory if it doesn't exist
        devcontainer_dir = project_path / ".devcontainer"
        ensure_directory(devcontainer_dir)

        # Generate project configuration
        project_name = project_path.name

        config = ProjectConfig(
            project_name=project_name,
            project_dir=project_path,
            compose_project_name=project_name,  # Will be sanitized by validator
        )

        # Create .env file
        env_file = devcontainer_dir / ".env"
        if not env_file.exists() or force:
            env_content = f"""# AI Agents Sandbox Project Configuration
# Auto-generated by ai-sbx init

PROJECT_NAME={config.project_name}
PROJECT_DIR={config.project_dir}
COMPOSE_PROJECT_NAME={config.compose_project_name}
"""
            env_file.write_text(env_content)
            console.print_success(f"Created {env_file}")

        # Create .user.env template if it doesn't exist
        user_env_file = devcontainer_dir / ".user.env"
        if not user_env_file.exists():
            user_env_content = """# User-specific configuration (add to .gitignore)
# Uncomment and modify as needed

# Preferred IDE for worktrees (vscode, pycharm, rider, goland, devcontainer)
# PREFERRED_IDE=vscode

# Upstream proxy configuration
# UPSTREAM_PROXY=socks5://localhost:8080
# NO_UPSTREAM=github.com,gitlab.com

# Additional whitelisted domains (comma or space separated)
# USER_WHITELIST_DOMAINS=api.mycompany.com,cdn.mycompany.com

# Docker configuration
# DOCKER_REGISTRY=my-registry.com
# ADDITIONAL_REGISTRIES=my-registry.com,artifactory.company.com
"""
            user_env_file.write_text(user_env_content)
            console.print_success(f"Created {user_env_file} template")

        # Set up file permissions for group collaboration
        await self._setup_project_permissions(project_path)

        # Set up git hooks if in a git repository
        if (project_path / ".git").exists():
            await self._setup_git_hooks(project_path)

        return config

    async def verify_system_installation(self) -> dict[str, bool]:
        """Verify that system installation is complete and working."""
        console.print_header("Verifying System Installation")

        results = {}

        # Check system commands - only the unified ai-sbx CLI
        commands = [
            "ai-sbx",
        ]

        for command in commands:
            command_path = which(command)
            if command_path:
                console.print_success(f"✓ {command} found at {command_path}")
                results[command] = True
            else:
                console.print_error(f"✗ {command} not found in PATH")
                results[command] = False

        # Check Docker availability
        docker_available = which("docker") is not None
        if docker_available:
            try:
                result = run_command(["docker", "--version"], timeout=5)
                if result.success:
                    console.print_success(f"✓ Docker: {result.stdout.strip()}")
                    results["docker"] = True
                else:
                    console.print_error("✗ Docker command failed")
                    results["docker"] = False
            except Exception as e:
                console.print_error(f"✗ Docker error: {e}")
                results["docker"] = False
        else:
            console.print_error("✗ Docker not found in PATH")
            results["docker"] = False

        # Check Git availability
        git_available = which("git") is not None
        if git_available:
            try:
                result = run_command(["git", "--version"], timeout=5)
                if result.success:
                    console.print_success(f"✓ Git: {result.stdout.strip()}")
                    results["git"] = True
                else:
                    console.print_error("✗ Git command failed")
                    results["git"] = False
            except Exception as e:
                console.print_error(f"✗ Git error: {e}")
                results["git"] = False
        else:
            console.print_error("✗ Git not found in PATH")
            results["git"] = False

        # Check directories
        directories = [
            self.user_config_dir,
            self.user_data_dir,
        ]

        for directory in directories:
            if directory.exists():
                console.print_success(f"✓ Directory: {directory}")
                results[f"dir_{directory.name}"] = True
            else:
                console.print_warning(
                    f"⚠ Directory will be created when needed: {directory}"
                )
                results[f"dir_{directory.name}"] = True  # This is OK

        return results

    async def _setup_project_permissions(self, project_path: Path) -> None:
        """Set up project permissions for group collaboration."""
        try:
            group_config = GroupConfig()
            results = await self.setup_group_permissions(project_path, group_config)
            
            if results["errors"]:
                for error in results["errors"]:
                    console.print_error(error)
            
            if results["warnings"]:
                for warning in results["warnings"]:
                    console.print_warning(warning)
                    
        except Exception as e:
            console.print_warning(f"Permission setup failed: {e}")

    async def _setup_git_hooks(self, project_path: Path) -> None:
        """Set up git hooks for the project."""
        git_hooks_dir = project_path / ".git" / "hooks"
        if not git_hooks_dir.exists():
            return

        # This would set up pre-commit hooks, etc.
        # For now, just log that we could set this up
        console.print_info("Git repository detected - hooks can be configured")

    async def start_docker_registry_proxy(self) -> bool:
        """Start docker registry proxy service."""
        console.print_step("Starting Docker registry proxy")

        try:
            # Check if docker-compose is available
            if not which("docker-compose"):
                console.print_error("docker-compose not found")
                return False

            # Look for docker-proxy directory
            project_root = find_project_root()
            if not project_root:
                console.print_error("Not in a project directory")
                return False

            docker_proxy_dir = project_root / "host" / "docker-proxy"
            if not docker_proxy_dir.exists():
                console.print_error(
                    f"Docker proxy configuration not found: {docker_proxy_dir}"
                )
                return False

            # Start the proxy
            result = await run_command_async(
                ["docker-compose", "up", "-d"], cwd=docker_proxy_dir
            )

            if result.success:
                console.print_success("Docker registry proxy started")
                return True
            else:
                console.print_error(f"Failed to start docker proxy: {result.stderr}")
                return False

        except Exception as e:
            console.print_error(f"Error starting docker proxy: {e}")
            return False

    async def stop_docker_registry_proxy(self) -> bool:
        """Stop docker registry proxy service."""
        console.print_step("Stopping Docker registry proxy")

        try:
            project_root = find_project_root()
            if not project_root:
                return False

            docker_proxy_dir = project_root / "host" / "docker-proxy"
            if not docker_proxy_dir.exists():
                return False

            result = await run_command_async(
                ["docker-compose", "down"], cwd=docker_proxy_dir
            )

            if result.success:
                console.print_success("Docker registry proxy stopped")
                return True
            else:
                console.print_warning(f"Failed to stop docker proxy: {result.stderr}")
                return False

        except Exception as e:
            console.print_warning(f"Error stopping docker proxy: {e}")
            return False

    async def check_required_tools(self) -> dict[str, dict[str, Any]]:
        """Check for required system tools."""
        tools = [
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
        
        results = {}
        for tool in tools:
            try:
                result = await run_command_async(tool.command, shell=True)
                
                tool_result = {
                    "name": tool.name,
                    "required": tool.required,
                    "available": result.success,
                    "version": None,
                    "error": None,
                    "install_instructions": tool.install_instructions,
                }
                
                if result.success:
                    # Try to get version if available
                    if tool.version_command:
                        try:
                            version_result = await run_command_async(tool.version_command, shell=True)
                            if version_result.success:
                                tool_result["version"] = version_result.stdout.strip()
                        except Exception:
                            pass
                            
                    console.print_success(f"✓ {tool.name}: Available")
                else:
                    tool_result["error"] = result.stderr or "Command not found"
                    status_symbol = "✗" if tool.required else "⚠"
                    console.print_error(f"{status_symbol} {tool.name}: Not available")
                
                results[tool.name] = tool_result
                
            except Exception as e:
                results[tool.name] = {
                    "name": tool.name,
                    "required": tool.required,
                    "available": False,
                    "error": str(e),
                    "install_instructions": tool.install_instructions,
                }
                console.print_error(f"✗ Failed to check {tool.name}: {e}")
        
        return results

    async def setup_group_permissions(self, project_path: Path, group_config: GroupConfig | None = None) -> dict[str, Any]:
        """Set up group permissions for collaboration."""
        if group_config is None:
            group_config = GroupConfig()
            
        results = {
            "group_created": False,
            "user_added_to_group": False,
            "permissions_set": False,
            "errors": [],
            "warnings": [],
        }
        
        # Skip group configuration on non-Unix systems
        if os.name != 'posix':
            results["warnings"].append("Group configuration skipped on non-Unix system")
            return results
            
        try:
            current_user_id = os.getuid()
            
            # Check if group exists
            try:
                existing_group = grp.getgrnam(group_config.group_name)
                console.print_info(f"Group {group_config.group_name} already exists with GID {existing_group.gr_gid}")
            except KeyError:
                # Group doesn't exist, try to create it
                try:
                    result = await run_command_async([
                        "sudo", "groupadd", 
                        "-g", str(group_config.group_id),
                        group_config.group_name
                    ])
                    
                    if result.success:
                        results["group_created"] = True
                        console.print_success(f"Created group: {group_config.group_name} (GID: {group_config.group_id})")
                    else:
                        results["errors"].append(f"Could not create group {group_config.group_name}: {result.stderr}")
                        return results
                        
                except Exception as e:
                    results["errors"].append(f"Could not create group {group_config.group_name}: {e}")
                    return results
            
            # Add current user to group
            try:
                current_user = pwd.getpwuid(current_user_id).pw_name
                result = await run_command_async([
                    "sudo", "usermod", "-a", "-G", group_config.group_name, current_user
                ])
                
                if result.success:
                    results["user_added_to_group"] = True
                    console.print_success(f"Added user {current_user} to group {group_config.group_name}")
                else:
                    results["warnings"].append(f"Could not add user to group: {result.stderr}")
                    
            except Exception as e:
                results["warnings"].append(f"Could not add user to group: {e}")
                
            # Set group permissions on project directory
            try:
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
                    
                    results["permissions_set"] = True
                    console.print_success(f"Configured group permissions for: {project_path}")
                    
                else:
                    results["warnings"].append(f"Could not set group permissions: {result.stderr}")
                    
            except Exception as e:
                results["warnings"].append(f"Could not configure group permissions: {e}")
                
        except Exception as e:
            results["errors"].append(f"Group configuration failed: {e}")
            
        return results

    async def setup_docker_registry_proxy(self, project_path: Path | None = None) -> dict[str, Any]:
        """Setup and start docker registry proxy."""
        results = {
            "proxy_started": False,
            "config_created": False,
            "errors": [],
            "warnings": [],
        }
        
        try:
            # Look for docker-proxy configuration
            proxy_compose_files = [
                Path.home() / ".ai_agents_sandbox" / "host" / "docker-proxy" / "docker-compose.yaml",
                get_ai_sbx_data_dir() / "docker-proxy" / "docker-compose.yaml",
            ]
            
            if project_path:
                proxy_compose_files.insert(0, project_path.parent / "host" / "docker-proxy" / "docker-compose.yaml")
            
            proxy_compose_file = None
            for compose_file in proxy_compose_files:
                if compose_file.exists():
                    proxy_compose_file = compose_file
                    break
                    
            if not proxy_compose_file:
                results["warnings"].append("Docker registry proxy configuration not found")
                return results
            
            # Check if already running
            result = await run_command_async([
                "docker", "compose", "-f", str(proxy_compose_file), "ps", "-q"
            ])
            
            if result.success and result.stdout.strip():
                console.print_info("Docker registry proxy already running")
                results["proxy_started"] = True
                return results
            
            # Start the proxy
            result = await run_command_async([
                "docker", "compose", "-f", str(proxy_compose_file), "up", "-d"
            ])
            
            if result.success:
                results["proxy_started"] = True
                console.print_success("Started docker registry proxy")
            else:
                results["errors"].append(f"Could not start docker registry proxy: {result.stderr}")
                
        except Exception as e:
            results["errors"].append(f"Docker registry proxy setup failed: {e}")
            
        return results

    async def get_system_info(self) -> dict[str, Any]:
        """Get comprehensive system information."""
        import platform
        
        info = {
            "platform": {
                "system": platform.system(),
                "release": platform.release(),
                "version": platform.version(),
                "machine": platform.machine(),
                "python_version": platform.python_version(),
            },
            "paths": {
                "user_bin": str(self.user_bin_dir),
                "user_share": str(self.user_share_dir),
                "user_config": str(self.user_config_dir),
                "user_data": str(self.user_data_dir),
                "current_working_directory": str(Path.cwd()),
                "home": str(Path.home()),
            },
            "environment": {
                "path": os.environ.get("PATH", "").split(os.pathsep),
                "shell": os.environ.get("SHELL"),
                "user": os.environ.get("USER"),
                "home": os.environ.get("HOME"),
            },
            "tools": await self.check_required_tools(),
        }
        
        # Add Docker info if available
        if which("docker"):
            try:
                result = await run_command_async(["docker", "info", "--format", "json"])
                if result.success:
                    import json
                    info["docker"] = json.loads(result.stdout)
            except Exception:
                pass
                
        # Add Git info if available
        if which("git"):
            try:
                config_result = await run_command_async(["git", "config", "--list", "--global"])
                if config_result.success:
                    git_config = {}
                    for line in config_result.stdout.split("\n"):
                        if "=" in line:
                            key, value = line.split("=", 1)
                            git_config[key] = value
                    info["git_config"] = git_config
            except Exception:
                pass
                
        return info

    def get_installation_instructions(self) -> str:
        """Get installation instructions for the current platform."""
        instructions = []
        
        instructions.append("# AI Agents Sandbox Installation")
        instructions.append("")
        instructions.append("## Current Status")
        instructions.append(f"- User bin directory: {self.user_bin_dir}")
        instructions.append(f"- User share directory: {self.user_share_dir}")
        instructions.append(f"- User config directory: {self.user_config_dir}")
        instructions.append(f"- User data directory: {self.user_data_dir}")
        instructions.append("")
        
        # Check if user bin is in PATH
        path_dirs = os.environ.get("PATH", "").split(os.pathsep)
        if str(self.user_bin_dir) not in path_dirs:
            instructions.append("## PATH Configuration")
            instructions.append("The user bin directory is not in your PATH. Add this line to your shell profile:")
            instructions.append("")
            instructions.append(f"export PATH=\"$PATH:{self.user_bin_dir}\"")
            instructions.append("")
            instructions.append("Shell profile locations:")
            instructions.append("- Bash: ~/.bashrc or ~/.bash_profile")
            instructions.append("- Zsh: ~/.zshrc")
            instructions.append("- Fish: ~/.config/fish/config.fish")
            instructions.append("")
            instructions.append("After adding the PATH, run: source ~/.bashrc (or restart your terminal)")
            instructions.append("")
        
        instructions.append("## Verification")
        instructions.append("After installation, verify with: ai-sbx --version")
        instructions.append("")
        
        return "\n".join(instructions)

    def _create_python_wrapper(self, source_dir: Path) -> str:
        """Create Python wrapper script for ai-sbx command."""
        return f"""#!/usr/bin/env python3
# AI Agents Sandbox CLI Wrapper
# Auto-generated by ai-sbx install

import sys
import os
from pathlib import Path

# Add the source directory to Python path
source_dir = Path("{source_dir}")
if source_dir.exists():
    sys.path.insert(0, str(source_dir))

try:
    # Import and run the CLI
    from ai_sbx.cli import main
    sys.exit(main())
except ImportError as e:
    print(f"Error: Could not import ai-sbx module: {{e}}", file=sys.stderr)
    print(f"Source directory: {{source_dir}}", file=sys.stderr)
    print("Make sure ai-sbx is installed correctly.", file=sys.stderr)
    sys.exit(1)
except Exception as e:
    print(f"Error: {{e}}", file=sys.stderr)
    sys.exit(1)
"""
