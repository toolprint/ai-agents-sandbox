"""Project initialization command with comprehensive setup."""

from __future__ import annotations

from pathlib import Path

from ..exceptions import ProjectInitError
from ..models.project import ProjectInitRequest
from ..services.project import ProjectService
from ..services.system import SystemService
from ..utils.console import console
from ..utils.paths import find_project_root


async def init_command(
    path: Path | None = None,
    *,
    force: bool = False,
) -> int:
    """Initialize project with comprehensive ai-sbx configuration."""
    console.print_header("AI Agents Sandbox Project Initialization")
    
    try:
        # Determine project path
        if path is None:
            path = Path.cwd()
            console.print_info(f"Using current directory: {path}")
        else:
            path = path.resolve()
            console.print_info(f"Using specified path: {path}")

        # Check if we're in a git repository
        project_root = find_project_root(path)
        if project_root:
            console.print_success(f"Git repository detected: {project_root}")
            # Use git repository root as project path
            path = project_root
        else:
            console.print_warning(
                "Not in a git repository - initializing standalone project"
            )

        # Initialize services
        project_service = ProjectService()
        system_service = SystemService()

        # Check if project already has configuration
        existing_config = await project_service.get_project_config(path)
        if existing_config and not force:
            console.print_warning("Project already has AI-SBX configuration")
            console.print_info("Use --force to overwrite existing configuration")
            console.print_info(f"Existing project: {existing_config.name}")
            return 0

        # Create comprehensive project initialization request
        init_request = ProjectInitRequest(
            path=path,
            force=force,
            skip_docker_proxy=False,
            skip_groups=False,
            skip_tools=False,
        )

        console.print_step("Starting comprehensive project initialization...")
        
        # Perform full project initialization
        results = await project_service.initialize_project(init_request)

        # Report results
        console.print_step("Initialization Summary:")
        
        if results.success:
            console.print_success("Project initialization completed successfully!")
            console.print_info(f"Project: {results.project.name}")
            console.print_info(f"Directory: {results.project.path}")
            
            # Show created files
            if results.created_files:
                console.print_info("Files created:")
                for file_path in results.created_files:
                    console.print_info(f"  ✓ {file_path}")
            
            # Show modified files  
            if results.modified_files:
                console.print_info("Files modified:")
                for file_path in results.modified_files:
                    console.print_info(f"  ✓ {file_path}")
                    
        else:
            console.print_error("Project initialization failed!")
            for error in results.errors:
                console.print_error(f"  ✗ {error}")

        # Show warnings
        if results.warnings:
            console.print_step("Warnings:")
            for warning in results.warnings:
                console.print_warning(f"  ⚠ {warning}")

        # Show tool check results
        if results.tools_checked:
            console.print_step("Tool Availability:")
            for tool_result in results.tools_checked:
                if tool_result["available"]:
                    version_info = f" ({tool_result['version']})" if tool_result.get("version") else ""
                    console.print_success(f"  ✓ {tool_result['name']}{version_info}")
                else:
                    status_symbol = "✗" if tool_result["required"] else "⚠"
                    console.print_warning(f"  {status_symbol} {tool_result['name']}: Not available")
                    if tool_result.get("install_instructions"):
                        console.print_info(f"    {tool_result['install_instructions']}")

        # Show group configuration results
        if results.groups_configured:
            console.print_success("  ✓ Group permissions configured for collaboration")
        
        # Show Docker registry proxy results
        if results.docker_proxy_started:
            console.print_success("  ✓ Docker registry proxy started")

        # Show next steps based on results
        console.print_header("Next Steps")
        
        console.print_step("Configuration:")
        console.print_info("1. Review and customize .devcontainer/.user.env for personal settings")
        console.print_info("2. Add any additional whitelisted domains to USER_WHITELIST_DOMAINS")
        console.print_info("3. Configure upstream proxy if needed (UPSTREAM_PROXY)")
        
        console.print_step("Development:")
        console.print_info("4. Open project in your preferred IDE:")
        
        # Show IDE-specific instructions
        available_ides = await system_service.check_required_tools()
        if "code" in str(available_ides) or any("vscode" in str(tool).lower() for tool in available_ides.values()):
            console.print_info("   - VS Code: code .")
            console.print_info("   - VS Code DevContainer: Click 'Reopen in Container' when prompted")
        
        console.print_info("   - PyCharm: Configure Docker Compose interpreter")
        console.print_info("     • File → Settings → Python Interpreter → Add → Docker Compose")
        console.print_info("     • Service: devcontainer")
        console.print_info("     • Python path: /usr/local/bin/python")
        
        console.print_step("Workflow:")
        console.print_info("5. Create worktrees for specific tasks:")
        console.print_info("   ai-sbx worktree create 'implement feature X'")
        console.print_info("6. Connect to existing worktrees:")
        console.print_info("   ai-sbx worktree connect")
        console.print_info("7. Start notification watcher (for host integration):")
        console.print_info("   ai-sbx notify")

        # Show git worktree information if applicable
        if results.project.is_git_worktree and results.project.parent_repo:
            console.print_step("Git Worktree Detected:")
            console.print_info(f"Parent repository: {results.project.parent_repo}")
            console.print_info("This worktree is automatically configured for the parent repository")

        # Show PATH information if needed
        path_instructions = system_service.get_installation_instructions()
        if "PATH Configuration" in path_instructions:
            console.print_step("Important:")
            console.print_warning("ai-sbx commands may not be in your PATH")
            console.print_info("See installation instructions with: ai-sbx install --help")

        return 0 if results.success else 1

    except ProjectInitError as e:
        console.print_error(f"Project initialization failed: {e}")
        return 1
    except Exception as e:
        console.print_error(f"Unexpected error during initialization: {e}")
        console.print_info("This is likely a bug. Please report it with the error details.")
        return 1
