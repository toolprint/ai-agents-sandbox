"""Git worktree management commands."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

import cyclopts
import questionary
from questionary import Choice

from ..exceptions import WorktreeError
from ..models.worktree import WorktreeCreateRequest
from ..services.git import GitService
from ..services.ide import IDEService
from ..services.project import ProjectService
from ..utils.console import console
from ..utils.paths import find_project_root
from ..utils.shell import run_command_async

if TYPE_CHECKING:
    from pathlib import Path

    from ..models.config import IDEType

# Create worktree subcommand app
worktree_app = cyclopts.App(name="worktree", help="Git worktree management")


@worktree_app.command
async def create(
    description: Annotated[
        str, cyclopts.Parameter(help="Task description for the worktree")
    ],
    *,
    branch: Annotated[
        str | None, cyclopts.Parameter(help="Custom branch name")
    ] = None,
    base: Annotated[
        str, cyclopts.Parameter(help="Base branch to branch from")
    ] = "main",
    no_init: Annotated[
        bool, cyclopts.Parameter(help="Skip worktree initialization")
    ] = False,
    template: Annotated[
        Path | None, cyclopts.Parameter(help="Template directory path")
    ] = None,
    ide: Annotated[
        IDEType | None, cyclopts.Parameter(help="IDE to launch after creation")
    ] = None,
) -> None:
    """Create a new git worktree for a task."""
    console.print_header("Creating Git Worktree")

    # Find project root
    project_root = find_project_root()
    if not project_root:
        raise WorktreeError("Not in a git repository or project directory")

    console.print_step(f"Project root: {project_root}")

    # Initialize services
    git_service = GitService(project_root)
    ide_service = IDEService()
    project_service = ProjectService()

    # Create worktree request
    request = WorktreeCreateRequest(
        description=description,
        branch_name=branch,
        base_branch=base,
        auto_initialize=not no_init,
        template_path=template,
    )

    console.print_step(f"Creating worktree for: {description}")
    console.print_info(f"Branch: {request.generate_branch_name()}")
    console.print_info(f"Path: {request.generate_worktree_name()}")

    # Create the worktree
    try:
        worktree = await git_service.create_worktree(request)
        console.print_success(f"Created worktree: {worktree.name}")
        console.print_info(f"Path: {worktree.path}")
        console.print_info(f"Branch: {worktree.branch}")
        
        # Show task information
        task_dir = worktree.path / "tasks" / worktree.branch
        if task_dir.exists():
            requirements_file = task_dir / "initial_requirements.md"
            console.print_info(f"Task folder: {task_dir}")
            if requirements_file.exists():
                console.print_info(f"Requirements: {requirements_file}")

        # Auto-initialize worktree project if requested
        if not no_init:
            console.print_step("Initializing worktree project...")
            try:
                from ..models.project import ProjectInitRequest
                
                init_request = ProjectInitRequest(
                    path=worktree.path,
                    force=False,
                    skip_docker_proxy=False,
                    skip_groups=True,  # Skip group setup for individual worktrees
                    skip_tools=True,   # Tools are already checked at system level
                )
                
                results = await project_service.initialize_project(init_request)
                
                if results.has_warnings:
                    for warning in results.warnings:
                        console.print_warning(f"Init warning: {warning}")
                        
                if results.has_errors:
                    for error in results.errors:
                        console.print_warning(f"Init error: {error}")
                else:
                    console.print_success("Worktree project initialized")
                    
            except Exception as e:
                console.print_warning(f"Failed to initialize worktree project: {e}")

        # IDE selection and launch
        if ide:
            # Launch specified IDE
            try:
                await ide_service.launch_ide_with_initialization(ide, worktree.path, auto_init=not no_init)
            except Exception as e:
                console.print_warning(f"Failed to launch {ide.value}: {e}")
        else:
            # Interactive IDE selection
            console.print_step("Detecting available IDEs...")
            
            # Get preferred IDE from configuration
            preferred_ide = await ide_service.get_preferred_ide_from_config(worktree.path)
            
            # Detect available IDEs
            available_ides = await ide_service.detect_available_ides()
            
            # Interactive IDE selection
            chosen_ide = await ide_service.interactive_ide_selection(
                worktree.path,
                available_ides,
                preferred_ide,
                save_preference=True
            )
            
            if chosen_ide:
                try:
                    await ide_service.launch_ide_with_initialization(
                        chosen_ide, worktree.path, auto_init=not no_init
                    )
                except Exception as e:
                    console.print_warning(f"Failed to launch {chosen_ide.value}: {e}")
                    console.print_info(f"You can manually open: {worktree.path}")
            else:
                console.print_info(f"You can manually open: {worktree.path}")

        # Ask if user wants to change directory to the worktree (like the bash script)
        if not ide or ide != IDEType.DEVCONTAINER:  # Skip for devcontainer (runs interactively)
            change_dir = await questionary.confirm(
                "Change directory to the new worktree?",
                default=True
            ).ask_async()
            
            if change_dir:
                import os
                os.chdir(worktree.path)
                console.print_success(f"Changed directory to: {worktree.path}")
                console.print_info("You are now in the worktree directory")
            else:
                console.print_info(f"You can change to worktree with: cd {worktree.path}")

    except WorktreeError as e:
        console.print_error(f"Failed to create worktree: {e}")
        raise


@worktree_app.command
async def connect() -> None:
    """Interactively select and connect to an existing worktree."""
    console.print_header("Connect to Worktree")

    # Find project root
    project_root = find_project_root()
    if not project_root:
        raise WorktreeError("Not in a git repository or project directory")

    # Initialize services
    git_service = GitService(project_root)
    ide_service = IDEService()

    # List worktrees
    worktrees = await git_service.list_worktrees()

    if not worktrees:
        console.print_info("No worktrees found")
        return

    # Create choices for interactive selection with enhanced information
    choices = []
    for wt in worktrees:
        status_icon = "●" if wt.is_active else "○"
        changes_info = ""
        if wt.has_changes:
            changes_info = f" [M{wt.uncommitted_changes}↑{wt.unpushed_commits}]"

        # Add task description if available
        task_description = ""
        task_dir = wt.path / "tasks" / wt.branch
        requirements_file = task_dir / "initial_requirements.md"
        if requirements_file.exists():
            try:
                content = requirements_file.read_text()
                # Extract task description from first line
                first_line = content.split("\n")[0]
                if first_line.startswith("# Task: "):
                    task_description = f" - {first_line[8:].strip()}"
            except Exception:
                pass

        title = f"{status_icon} {wt.display_name} [{wt.branch}]{changes_info}{task_description}"
        choices.append(Choice(title=title, value=wt))

    # Interactive selection
    selected = await questionary.select(
        "Select a worktree to connect to:",
        choices=choices,
    ).ask_async()

    if not selected:
        console.print_info("No worktree selected")
        return

    console.print_step(f"Selected: {selected.name}")
    
    # Show additional worktree information
    console.print_info(f"Path: {selected.path}")
    console.print_info(f"Branch: {selected.branch}")
    if selected.has_changes:
        console.print_warning(f"Has {selected.uncommitted_changes} uncommitted changes and {selected.unpushed_commits} unpushed commits")

    # Detect Docker environment
    console.print_step("Checking Docker environment...")
    docker_info = await git_service.detect_docker_environment(selected.path)
    
    if docker_info["has_devcontainer"]:
        console.print_info("✓ DevContainer configuration found")
    if docker_info["has_docker_compose"]:
        console.print_info(f"✓ Docker Compose found with services: {', '.join(docker_info['compose_services'])}")
        if docker_info["containers_running"]:
            console.print_info("✓ Docker containers are running")
        else:
            console.print_info("○ Docker containers are not running")
    
    # Check for container shell access option
    container_shell_available = (
        docker_info["has_docker_compose"] and 
        docker_info["containers_running"] and 
        len(docker_info["compose_services"]) > 0
    )

    # Get preferred IDE from configuration
    preferred_ide = await ide_service.get_preferred_ide_from_config(selected.path)
    
    # Detect available IDEs
    available_ides = await ide_service.detect_available_ides()
    
    # Add container shell option if available
    connection_choices = []
    if container_shell_available:
        connection_choices.append(Choice(
            title="Connect to running container shell",
            value="container_shell"
        ))
    
    # Add IDE options
    ide_choices = [
        Choice(title=ide_type.value.replace("_", " ").title(), value=ide_type)
        for ide_type, path in available_ides.items() if path is not None
    ]
    
    connection_choices.extend(ide_choices)
    connection_choices.append(Choice(title="Skip (open manually later)", value=None))
    
    if not connection_choices:
        console.print_warning("No connection options available")
        console.print_info(f"You can manually open: {selected.path}")
        return

    # Select connection method
    connection_choice = await questionary.select(
        "How would you like to connect?",
        choices=connection_choices
    ).ask_async()

    if connection_choice is None:
        console.print_info("No connection method selected")
        console.print_info(f"You can manually open: {selected.path}")
        return

    if connection_choice == "container_shell":
        # Connect to container shell
        console.print_step("Connecting to container shell...")
        try:
            # Find the main service to connect to
            service_name = docker_info["compose_services"][0]  # Use first service
            if "devcontainer" in docker_info["compose_services"]:
                service_name = "devcontainer"
            
            console.print_info(f"Connecting to service: {service_name}")
            
            # Execute interactive shell in container
            result = await run_command_async([
                "docker", "compose", "exec", service_name, "/bin/zsh"
            ], cwd=selected.path, interactive=True)
            
            if not result.success:
                # Fallback to bash
                result = await run_command_async([
                    "docker", "compose", "exec", service_name, "/bin/bash"
                ], cwd=selected.path, interactive=True)
                
            if result.success:
                console.print_success("Container shell session ended")
            else:
                console.print_error(f"Failed to connect to container: {result.stderr}")
                
        except Exception as e:
            console.print_error(f"Failed to connect to container: {e}")
    else:
        # Launch IDE
        try:
            await ide_service.launch_ide_with_initialization(
                connection_choice, selected.path, auto_init=False
            )
            console.print_success(f"Launched {connection_choice.value} with {selected.name}")
            
            # Save preference if not devcontainer
            if connection_choice != IDEType.DEVCONTAINER:
                await ide_service.save_preferred_ide(connection_choice, selected.path)
                
        except Exception as e:
            console.print_error(f"Failed to launch IDE: {e}")
            console.print_info(f"You can manually open: {selected.path}")


@worktree_app.command
async def remove(
    names: Annotated[list[str], cyclopts.Parameter(help="Worktree names to remove")],
    *,
    branch: Annotated[bool, cyclopts.Parameter(help="Also remove the branch")] = False,
    force: Annotated[
        bool, cyclopts.Parameter(help="Force removal even with changes")
    ] = False,
    interactive: Annotated[
        bool, cyclopts.Parameter(help="Interactive selection mode")
    ] = False,
    cleanup_containers: Annotated[
        bool, cyclopts.Parameter(help="Cleanup Docker containers and volumes")
    ] = True,
) -> None:
    """Remove one or more git worktrees with container cleanup."""
    console.print_header("Remove Worktrees")

    # Find project root
    project_root = find_project_root()
    if not project_root:
        raise WorktreeError("Not in a git repository or project directory")

    # Initialize service
    git_service = GitService(project_root)

    # Interactive mode or no names provided
    if interactive or not names:
        worktrees = await git_service.list_worktrees()

        if not worktrees:
            console.print_info("No worktrees found")
            return

        # Create choices with enhanced information
        choices = []
        for wt in worktrees:
            status_icon = "●" if wt.is_active else "○"
            changes_info = ""
            if wt.has_changes:
                changes_info = " [CHANGES!]"

            # Check for Docker containers
            docker_info = await git_service.detect_docker_environment(wt.path)
            container_info = ""
            if docker_info["has_docker_compose"] and docker_info["containers_running"]:
                container_info = " [CONTAINERS]"

            # Add task description if available
            task_description = ""
            task_dir = wt.path / "tasks" / wt.branch
            requirements_file = task_dir / "initial_requirements.md"
            if requirements_file.exists():
                try:
                    content = requirements_file.read_text()
                    first_line = content.split("\n")[0]
                    if first_line.startswith("# Task: "):
                        task_description = f" - {first_line[8:].strip()[:40]}..."
                except Exception:
                    pass

            title = f"{status_icon} {wt.display_name} [{wt.branch}]{changes_info}{container_info}{task_description}"
            choices.append(Choice(title=title, value=wt))

        if not choices:
            console.print_info("No worktrees available for removal")
            return

        selected_worktrees = await questionary.checkbox(
            "Select worktrees to remove:",
            choices=choices,
        ).ask_async()

        if not selected_worktrees:
            console.print_info("No worktrees selected")
            return

        # Convert to names for processing
        names = [wt.name for wt in selected_worktrees]

    if not names:
        console.print_warning("No worktree names provided")
        return

    # Show what will be removed
    console.print_step("Analyzing worktrees to remove...")
    worktrees_to_remove = []
    
    for name in names:
        worktrees = await git_service.list_worktrees()
        target_worktree = None
        
        for wt in worktrees:
            if wt.name == name or name in wt.name or name in wt.branch:
                target_worktree = wt
                break
        
        if target_worktree:
            # Check for containers and changes
            docker_info = await git_service.detect_docker_environment(target_worktree.path)
            has_containers = docker_info["has_docker_compose"] and docker_info["containers_running"]
            
            worktrees_to_remove.append({
                "worktree": target_worktree,
                "has_containers": has_containers,
                "docker_info": docker_info
            })
            
            console.print_info(f"Will remove: {target_worktree.name}")
            if target_worktree.has_changes:
                console.print_warning(f"  Has {target_worktree.uncommitted_changes} uncommitted changes and {target_worktree.unpushed_commits} unpushed commits")
            if has_containers:
                console.print_warning(f"  Has running containers: {', '.join(docker_info['compose_services'])}")

    if not worktrees_to_remove:
        console.print_error("No matching worktrees found")
        return

    # Confirmation with detailed information
    name_list = ", ".join([info["worktree"].name for info in worktrees_to_remove])
    action_parts = []
    
    if branch:
        action_parts.append("remove branches")
    if cleanup_containers:
        action_parts.append("cleanup containers")
    action_parts.append("remove worktrees")
    
    action_desc = " and ".join(action_parts)
    
    # Show containers that will be cleaned up
    containers_to_cleanup = [info for info in worktrees_to_remove if info["has_containers"]]
    if cleanup_containers and containers_to_cleanup:
        console.print_warning("Docker containers will be stopped and removed:")
        for info in containers_to_cleanup:
            services = ", ".join(info["docker_info"]["compose_services"])
            console.print_warning(f"  {info['worktree'].name}: {services}")

    confirmed = await questionary.confirm(
        f"Are you sure you want to {action_desc} for {len(worktrees_to_remove)} worktree(s): {name_list}?"
    ).ask_async()

    if not confirmed:
        console.print_info("Operation cancelled")
        return

    # Remove each worktree with container cleanup
    results = []
    total_containers_cleaned = 0
    total_volumes_cleaned = 0
    
    for info in worktrees_to_remove:
        worktree = info["worktree"]
        has_containers = info["has_containers"]
        
        try:
            console.print_step(f"Removing {worktree.name}")
            
            # Cleanup containers first if requested
            if cleanup_containers and has_containers:
                console.print_step(f"Cleaning up containers for {worktree.name}...")
                cleanup_results = await git_service.cleanup_worktree_containers(worktree)
                
                if cleanup_results["errors"]:
                    for error in cleanup_results["errors"]:
                        console.print_warning(f"Container cleanup error: {error}")
                else:
                    total_containers_cleaned += cleanup_results["containers_removed"]
                    total_volumes_cleaned += cleanup_results["volumes_removed"]
                    console.print_success(f"Cleaned up containers for {worktree.name}")
            
            # Remove the worktree
            await git_service.remove_worktree(worktree.name, remove_branch=branch, force=force)
            console.print_success(f"Removed worktree: {worktree.name}")
            results.append((worktree.name, True, None))
            
        except WorktreeError as e:
            console.print_error(f"Failed to remove {worktree.name}: {e}")
            results.append((worktree.name, False, str(e)))
        except Exception as e:
            console.print_error(f"Unexpected error removing {worktree.name}: {e}")
            results.append((worktree.name, False, str(e)))

    # Summary
    successful = sum(1 for _, success, _ in results if success)
    failed = len(results) - successful

    console.print_step("Removal Summary:")
    console.print_info(f"Successfully removed: {successful}")
    if failed > 0:
        console.print_error(f"Failed to remove: {failed}")
    
    if cleanup_containers:
        console.print_info(f"Containers cleaned: {total_containers_cleaned}")
        console.print_info(f"Volumes cleaned: {total_volumes_cleaned}")
    
    # Show failed removals
    failed_results = [(name, error) for name, success, error in results if not success]
    if failed_results:
        console.print_step("Failed removals:")
        for name, error in failed_results:
            console.print_error(f"  {name}: {error}")


@worktree_app.command
async def list() -> None:
    """List all git worktrees with status information."""
    console.print_header("Git Worktrees")

    # Find project root
    project_root = find_project_root()
    if not project_root:
        raise WorktreeError("Not in a git repository or project directory")

    # Initialize service
    git_service = GitService(project_root)

    # Get worktrees
    worktrees = await git_service.list_worktrees()

    if not worktrees:
        console.print_info("No worktrees found")
        console.print_info("Create one with: ai-sbx worktree create 'task description'")
        return

    # Print table
    console.print_worktree_table(worktrees)

    # Print summary
    active_count = sum(1 for wt in worktrees if wt.is_active)
    with_changes = sum(1 for wt in worktrees if wt.has_changes)

    console.print_step(
        f"Found {len(worktrees)} worktrees ({active_count} active, {with_changes} with changes)"
    )


# Export the command group
worktree_command = worktree_app
