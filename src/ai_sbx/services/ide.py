"""IDE detection and launching service."""

from __future__ import annotations

import os
import platform
from pathlib import Path
from typing import Any

import questionary
from questionary import Choice

from ..exceptions import IDEError
from ..models.config import IDEType
from ..utils.console import console
from ..utils.shell import run_command_async, which
from .project import ProjectService


class IDEService:
    """Service for IDE detection and launching."""

    def __init__(self) -> None:
        """Initialize IDE service."""
        self.system = platform.system().lower()
        self.project_service = ProjectService()

    async def detect_available_ides(self) -> dict[IDEType, Path | None]:
        """Detect available IDEs on the system."""
        ides = {}

        for ide_type in IDEType:
            ide_path = await self._find_ide_executable(ide_type)
            ides[ide_type] = ide_path

        return ides

    async def launch_ide(
        self,
        ide_type: IDEType,
        project_path: Path,
        wait: bool = False,
    ) -> None:
        """Launch IDE with the specified project."""
        ide_path = await self._find_ide_executable(ide_type)

        if not ide_path:
            raise IDEError(
                f"IDE not found: {ide_type.value}",
                ide_type=ide_type.value,
            )

        console.print_step(f"Launching {ide_type.value} with project {project_path}")

        try:
            if ide_type == IDEType.VSCODE:
                await self._launch_vscode(ide_path, project_path, wait)
            elif ide_type == IDEType.PYCHARM:
                await self._launch_pycharm(ide_path, project_path, wait)
            elif ide_type == IDEType.RIDER:
                await self._launch_rider(ide_path, project_path, wait)
            elif ide_type == IDEType.GOLAND:
                await self._launch_goland(ide_path, project_path, wait)
            elif ide_type == IDEType.DEVCONTAINER:
                await self._launch_devcontainer(project_path, wait)
            else:
                raise IDEError(
                    f"Unsupported IDE type: {ide_type.value}",
                    ide_type=ide_type.value,
                )

            console.print_success(f"Launched {ide_type.value}")

        except Exception as e:
            raise IDEError(
                f"Failed to launch {ide_type.value}: {e}",
                ide_type=ide_type.value,
            ) from e

    async def _find_ide_executable(self, ide_type: IDEType) -> Path | None:
        """Find executable path for the specified IDE."""
        if ide_type == IDEType.VSCODE:
            return await self._find_vscode()
        elif ide_type == IDEType.PYCHARM:
            return await self._find_pycharm()
        elif ide_type == IDEType.RIDER:
            return await self._find_rider()
        elif ide_type == IDEType.GOLAND:
            return await self._find_goland()
        elif ide_type == IDEType.DEVCONTAINER:
            # Check for devcontainer CLI
            devcontainer_path = which("devcontainer")
            if devcontainer_path:
                return devcontainer_path
            # Fallback to VS Code for devcontainer extension
            return await self._find_vscode()

        return None

    async def _find_vscode(self) -> Path | None:
        """Find VS Code executable."""
        # Try common executable names
        executables = ["code", "code-insiders"]

        for exe in executables:
            path = which(exe)
            if path:
                return path

        # Platform-specific paths
        if self.system == "darwin":
            # macOS paths
            apps = [
                "/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code",
                "/Applications/Visual Studio Code - Insiders.app/Contents/Resources/app/bin/code",
                "~/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code",
            ]

            for app in apps:
                path = Path(app).expanduser()
                if path.exists():
                    return path

        elif self.system == "linux":
            # Linux paths
            paths = [
                "/usr/bin/code",
                "/usr/local/bin/code",
                "/snap/bin/code",
                "/var/lib/flatpak/exports/bin/com.visualstudio.code",
            ]

            for path_str in paths:
                path = Path(path_str)
                if path.exists():
                    return path

        elif self.system == "windows":
            # Windows paths
            paths = [
                Path(os.environ.get("LOCALAPPDATA", ""))
                / "Programs"
                / "Microsoft VS Code"
                / "Code.exe",
                Path(os.environ.get("PROGRAMFILES", ""))
                / "Microsoft VS Code"
                / "Code.exe",
                Path(os.environ.get("PROGRAMFILES(X86)", ""))
                / "Microsoft VS Code"
                / "Code.exe",
            ]

            for path in paths:
                if path.exists():
                    return path

        return None

    async def _find_pycharm(self) -> Path | None:
        """Find PyCharm executable."""
        # Try common executable names
        executables = ["pycharm", "pycharm-professional", "pycharm-community"]

        for exe in executables:
            path = which(exe)
            if path:
                return path

        # Platform-specific paths
        if self.system == "darwin":
            # macOS paths
            apps = [
                "/Applications/PyCharm.app/Contents/MacOS/pycharm",
                "/Applications/PyCharm Professional.app/Contents/MacOS/pycharm",
                "/Applications/PyCharm CE.app/Contents/MacOS/pycharm",
            ]

            for app in apps:
                path = Path(app)
                if path.exists():
                    return path

        elif self.system == "linux":
            # Linux paths - look in common JetBrains installation directories
            jetbrains_dirs = [
                Path.home()
                / ".local"
                / "share"
                / "JetBrains"
                / "Toolbox"
                / "apps"
                / "PyCharm-P",
                Path.home()
                / ".local"
                / "share"
                / "JetBrains"
                / "Toolbox"
                / "apps"
                / "PyCharm-C",
                Path("/opt/pycharm-professional"),
                Path("/opt/pycharm-community"),
            ]

            for jetbrains_dir in jetbrains_dirs:
                if jetbrains_dir.exists():
                    # Look for pycharm.sh in bin directory
                    for version_dir in jetbrains_dir.iterdir():
                        if version_dir.is_dir():
                            pycharm_script = version_dir / "bin" / "pycharm.sh"
                            if pycharm_script.exists():
                                return pycharm_script

        return None

    async def _find_rider(self) -> Path | None:
        """Find JetBrains Rider executable."""
        executables = ["rider"]

        for exe in executables:
            path = which(exe)
            if path:
                return path

        # Similar to PyCharm, look in JetBrains installation directories
        if self.system == "darwin":
            apps = [
                "/Applications/Rider.app/Contents/MacOS/rider",
            ]

            for app in apps:
                path = Path(app)
                if path.exists():
                    return path

        elif self.system == "linux":
            jetbrains_dirs = [
                Path.home()
                / ".local"
                / "share"
                / "JetBrains"
                / "Toolbox"
                / "apps"
                / "Rider",
                Path("/opt/rider"),
            ]

            for jetbrains_dir in jetbrains_dirs:
                if jetbrains_dir.exists():
                    for version_dir in jetbrains_dir.iterdir():
                        if version_dir.is_dir():
                            rider_script = version_dir / "bin" / "rider.sh"
                            if rider_script.exists():
                                return rider_script

        return None

    async def _find_goland(self) -> Path | None:
        """Find JetBrains GoLand executable."""
        executables = ["goland"]

        for exe in executables:
            path = which(exe)
            if path:
                return path

        # Similar to other JetBrains IDEs
        if self.system == "darwin":
            apps = [
                "/Applications/GoLand.app/Contents/MacOS/goland",
            ]

            for app in apps:
                path = Path(app)
                if path.exists():
                    return path

        elif self.system == "linux":
            jetbrains_dirs = [
                Path.home()
                / ".local"
                / "share"
                / "JetBrains"
                / "Toolbox"
                / "apps"
                / "Goland",
                Path("/opt/goland"),
            ]

            for jetbrains_dir in jetbrains_dirs:
                if jetbrains_dir.exists():
                    for version_dir in jetbrains_dir.iterdir():
                        if version_dir.is_dir():
                            goland_script = version_dir / "bin" / "goland.sh"
                            if goland_script.exists():
                                return goland_script

        return None

    async def _launch_vscode(
        self, vscode_path: Path, project_path: Path, wait: bool
    ) -> None:
        """Launch VS Code."""
        cmd = [str(vscode_path), str(project_path)]
        if not wait:
            cmd.append("--new-window")

        result = await run_command_async(cmd)
        if result.failed:
            raise IDEError(
                f"Failed to launch VS Code: {result.stderr}",
                ide_type=IDEType.VSCODE.value,
            )

    async def _launch_pycharm(
        self, pycharm_path: Path, project_path: Path, wait: bool
    ) -> None:
        """Launch PyCharm."""
        cmd = [str(pycharm_path)]
        if not wait:
            cmd.append("nosplash")
        cmd.append(str(project_path))

        result = await run_command_async(cmd)
        if result.failed:
            raise IDEError(
                f"Failed to launch PyCharm: {result.stderr}",
                ide_type=IDEType.PYCHARM.value,
            )

    async def _launch_rider(
        self, rider_path: Path, project_path: Path, wait: bool
    ) -> None:
        """Launch JetBrains Rider."""
        cmd = [str(rider_path)]
        if not wait:
            cmd.append("nosplash")
        cmd.append(str(project_path))

        result = await run_command_async(cmd)
        if result.failed:
            raise IDEError(
                f"Failed to launch Rider: {result.stderr}",
                ide_type=IDEType.RIDER.value,
            )

    async def _launch_goland(
        self, goland_path: Path, project_path: Path, wait: bool
    ) -> None:
        """Launch JetBrains GoLand."""
        cmd = [str(goland_path)]
        if not wait:
            cmd.append("nosplash")
        cmd.append(str(project_path))

        result = await run_command_async(cmd)
        if result.failed:
            raise IDEError(
                f"Failed to launch GoLand: {result.stderr}",
                ide_type=IDEType.GOLAND.value,
            )

    async def _launch_devcontainer(self, project_path: Path, wait: bool) -> None:
        """Launch project in devcontainer (VS Code with devcontainer extension)."""
        # Check if devcontainer CLI is available
        devcontainer_cmd = which("devcontainer")
        if devcontainer_cmd:
            # Use devcontainer CLI directly
            await self._launch_devcontainer_interactive(project_path)
            return
            
        # Fallback: Check if VS Code is available for devcontainer extension
        vscode_path = await self._find_vscode()
        if not vscode_path:
            raise IDEError(
                "Neither devcontainer CLI nor VS Code is available for devcontainer support",
                ide_type=IDEType.DEVCONTAINER.value,
            )

        # Check if devcontainer directory exists
        devcontainer_dir = project_path / ".devcontainer"
        if not devcontainer_dir.exists():
            raise IDEError(
                f"No .devcontainer directory found in {project_path}",
                ide_type=IDEType.DEVCONTAINER.value,
            )

        # Launch VS Code with devcontainer command
        cmd = [
            str(vscode_path),
            "--folder-uri",
            f"vscode-remote://dev-container+{project_path.as_uri()}/workspaces/{project_path.name}",
        ]

        result = await run_command_async(cmd)
        if result.failed:
            # Fallback: try regular VS Code launch
            console.print_warning("Devcontainer launch failed, trying regular VS Code")
            await self._launch_vscode(vscode_path, project_path, wait)

    async def get_preferred_ide(self, config_ides: list[IDEType]) -> IDEType | None:
        """Get the preferred IDE from available options."""
        available_ides = await self.detect_available_ides()

        # Filter to only available IDEs
        available_ide_types = [
            ide_type for ide_type, path in available_ides.items() if path is not None
        ]

        # Return first preferred IDE that's available
        for ide_type in config_ides:
            if ide_type in available_ide_types:
                return ide_type

        # Return first available IDE
        if available_ide_types:
            return available_ide_types[0]

        return None

    async def print_available_ides(self) -> None:
        """Print information about available IDEs."""
        console.print_header("Available IDEs")

        available_ides = await self.detect_available_ides()

        for ide_type, path in available_ides.items():
            if path:
                console.print_success(f"✓ {ide_type.value}: {path}")
            else:
                console.print_info(f"✗ {ide_type.value}: Not found")

        if not any(available_ides.values()):
            console.print_warning(
                "No IDEs detected. Install VS Code, PyCharm, or other supported IDEs."
            )

    async def get_preferred_ide_from_config(self, project_path: Path | None = None) -> IDEType | None:
        """Get preferred IDE from project configuration."""
        if project_path is None:
            project_path = Path.cwd()
            
        # Try to get from .user.env first (user-specific settings)
        user_env_file = project_path / ".devcontainer" / ".user.env"
        if user_env_file.exists():
            try:
                content = user_env_file.read_text()
                for line in content.split("\n"):
                    line = line.strip()
                    if line.startswith("PREFERRED_IDE="):
                        ide_value = line.split("=", 1)[1].strip('"\'')
                        try:
                            return IDEType(ide_value)
                        except ValueError:
                            pass
            except Exception:
                pass
                
        # Fall back to .env file
        env_file = project_path / ".devcontainer" / ".env"
        if env_file.exists():
            try:
                content = env_file.read_text()
                for line in content.split("\n"):
                    line = line.strip()
                    if line.startswith("PREFERRED_IDE="):
                        ide_value = line.split("=", 1)[1].strip('"\'')
                        try:
                            return IDEType(ide_value)
                        except ValueError:
                            pass
            except Exception:
                pass
                
        return None

    async def save_preferred_ide(self, ide_type: IDEType, project_path: Path | None = None) -> None:
        """Save preferred IDE to .user.env file."""
        if project_path is None:
            project_path = Path.cwd()
            
        user_env_file = project_path / ".devcontainer" / ".user.env"
        
        # Ensure .devcontainer directory exists
        user_env_file.parent.mkdir(parents=True, exist_ok=True)
        
        # Create .user.env if it doesn't exist
        if not user_env_file.exists():
            template_content = """# User-specific settings (gitignored)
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
            user_env_file.write_text(template_content)
            
        # Update or add PREFERRED_IDE setting
        try:
            content = user_env_file.read_text()
            lines = content.split("\n")
            
            # Remove existing PREFERRED_IDE line if present
            lines = [line for line in lines if not line.strip().startswith("PREFERRED_IDE=")]
            
            # Add new PREFERRED_IDE setting
            lines.append(f"PREFERRED_IDE={ide_type.value}")
            
            user_env_file.write_text("\n".join(lines))
            console.print_info(f"Saved IDE preference to .user.env: {ide_type.value}")
            
        except Exception as e:
            console.print_warning(f"Failed to save IDE preference: {e}")

    async def interactive_ide_selection(
        self, 
        project_path: Path,
        available_ides: dict[IDEType, Path | None] | None = None,
        preferred_ide: IDEType | None = None,
        save_preference: bool = True
    ) -> IDEType | None:
        """Interactive IDE selection with preference handling."""
        if available_ides is None:
            available_ides = await self.detect_available_ides()
            
        # Filter to only available IDEs
        available_ide_types = [
            ide_type for ide_type, path in available_ides.items() if path is not None
        ]
        
        if not available_ide_types:
            console.print_warning("No supported IDEs found in PATH")
            console.print_info(f"You can open the project manually from: {project_path}")
            return None
            
        if len(available_ide_types) == 1:
            # Only one IDE available, use it directly
            chosen_ide = available_ide_types[0]
            console.print_step(f"Only one IDE available: {chosen_ide.value}")
            
            if save_preference:
                await self.save_preferred_ide(chosen_ide, project_path)
                
            return chosen_ide
            
        # Multiple IDEs available - check preference first
        if preferred_ide and preferred_ide in available_ide_types:
            # Ask if user wants to use preferred IDE
            use_preferred = await questionary.confirm(
                f"Open in {preferred_ide.value.replace('_', ' ').title()}?",
                default=True
            ).ask_async()
            
            if use_preferred:
                return preferred_ide
                
        # Show selection menu
        choices = []
        for ide_type in available_ide_types:
            display_name = ide_type.value.replace("_", " ").title()
            choices.append(Choice(title=display_name, value=ide_type))
            
        choices.append(Choice(title="Skip (open manually later)", value=None))
        
        chosen_ide = await questionary.select(
            "Select IDE to launch:",
            choices=choices
        ).ask_async()
        
        if chosen_ide is None:
            console.print_info(f"Skipping IDE launch. You can open the project manually from: {project_path}")
            return None
            
        # Ask to save preference (except for devcontainer which is session-specific)
        if save_preference and chosen_ide != IDEType.DEVCONTAINER:
            save_pref = await questionary.confirm(
                f"Save {chosen_ide.value.replace('_', ' ').title()} as preferred IDE for this project?",
                default=False
            ).ask_async()
            
            if save_pref:
                await self.save_preferred_ide(chosen_ide, project_path)
                
        return chosen_ide

    async def launch_ide_with_initialization(
        self,
        ide_type: IDEType,
        project_path: Path,
        auto_init: bool = True
    ) -> None:
        """Launch IDE with project initialization (like ai-sbx-init-project)."""
        try:
            # Always run project initialization to ensure proper setup
            if auto_init:
                console.print_info("Initializing project for AI Sandbox...")
                from ..models.project import ProjectInitRequest
                
                init_request = ProjectInitRequest(
                    path=project_path,
                    force=False,  # Don't overwrite existing config
                    skip_docker_proxy=False,
                    skip_groups=False,
                    skip_tools=False,
                )
                
                results = await self.project_service.initialize_project(init_request)
                
                if results.has_errors:
                    console.print_warning("Project initialization had errors, but continuing...")
                    for error in results.errors:
                        console.print_warning(f"  - {error}")
                        
            # Special handling for devcontainer
            if ide_type == IDEType.DEVCONTAINER:
                await self._launch_devcontainer_interactive(project_path)
                return
                
            # Launch regular IDE
            await self.launch_ide(ide_type, project_path, wait=False)
            
        except Exception as e:
            console.print_error(f"Failed to launch IDE: {e}")
            console.print_info(f"You can manually open: {project_path}")
            raise

    async def _launch_devcontainer_interactive(self, project_path: Path) -> None:
        """Launch devcontainer with interactive shell."""
        console.print_status("Preparing DevContainer environment...")
        
        try:
            # Change to project directory
            original_cwd = Path.cwd()
            os.chdir(project_path)
            
            # Start the devcontainer
            result = await run_command_async(
                ["devcontainer", "up", "--workspace-folder", "."],
                cwd=project_path
            )
            
            if result.success:
                console.print_success("DevContainer started successfully")
                
                # Open interactive shell in the devcontainer
                console.print_status("Opening shell in DevContainer...")
                await run_command_async(
                    ["devcontainer", "exec", "--workspace-folder", ".", "/bin/zsh"],
                    cwd=project_path,
                    interactive=True
                )
                
                console.print_status("DevContainer session ended")
            else:
                raise IDEError(f"Failed to start DevContainer: {result.stderr}")
                
        finally:
            # Restore original working directory
            os.chdir(original_cwd)

    async def connect_to_existing_worktree(
        self, 
        worktree_configs: list[Any],  # WorktreeConfig from git service
        auto_init: bool = True
    ) -> None:
        """Connect to an existing worktree with IDE selection."""
        if not worktree_configs:
            console.print_info("No worktrees found")
            return
            
        # Create choices for interactive selection  
        choices = []
        for wt in worktree_configs:
            status_icon = "●" if wt.is_active else "○"
            changes_info = ""
            if wt.has_changes:
                changes_info = f" [M{wt.uncommitted_changes}↑{wt.unpushed_commits}]"
                
            title = f"{status_icon} {wt.display_name} [{wt.branch}]{changes_info}"
            choices.append(Choice(title=title, value=wt))
            
        # Interactive selection
        selected = await questionary.select(
            "Select a worktree to connect to:",
            choices=choices
        ).ask_async()
        
        if not selected:
            console.print_info("No worktree selected")
            return
            
        console.print_step(f"Selected: {selected.name}")
        
        # Get preferred IDE for this project
        preferred_ide = await self.get_preferred_ide_from_config(selected.path)
        
        # Detect available IDEs
        available_ides = await self.detect_available_ides()
        
        # Interactive IDE selection
        chosen_ide = await self.interactive_ide_selection(
            selected.path,
            available_ides,
            preferred_ide,
            save_preference=True
        )
        
        if chosen_ide:
            # Launch IDE with initialization
            await self.launch_ide_with_initialization(
                chosen_ide, selected.path, auto_init=auto_init
            )
        else:
            console.print_info(f"You can manually open: {selected.path}")
