"""Configuration management commands."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Annotated

import cyclopts

from ..exceptions import ConfigurationError
from ..services.config import ConfigService
from ..utils.console import console

# Create config subcommand app
config = cyclopts.App(name="config", help="Configuration management")


@config.command
def show(
    *,
    format: Annotated[
        str,
        cyclopts.Parameter(help="Output format (choices: table, json, yaml)"),
    ] = "table",
    global_only: Annotated[
        bool, cyclopts.Parameter(help="Show only global configuration")
    ] = False,
) -> None:
    """Show current configuration settings."""
    # Validate format parameter
    if format not in ["table", "json", "yaml"]:
        console.print(f"[red]Invalid format: {format}. Valid choices: table, json, yaml[/red]")
        raise SystemExit(1)
        
    try:
        config_service = ConfigService()
        
        if global_only:
            global_config = config_service.get_global_config()
            config_data = {"global": global_config.model_dump()}
        else:
            global_config, project_config = config_service.get_merged_config()
            config_data = {
                "global": global_config.model_dump(),
                "project": project_config.model_dump() if project_config else None,
                "effective_worktree_settings": config_service.get_effective_worktree_settings()
            }
        
        if format == "json":
            # Convert Path objects to strings for JSON serialization
            def convert_paths(obj: Any) -> Any:
                if isinstance(obj, Path):
                    return str(obj)
                elif isinstance(obj, dict):
                    return {k: convert_paths(v) for k, v in obj.items()}
                elif isinstance(obj, list):
                    return [convert_paths(item) for item in obj]
                return obj
            
            serializable_data = convert_paths(config_data)
            console.print(json.dumps(serializable_data, indent=2))
            
        elif format == "yaml":
            try:
                import yaml
                # Convert Path objects to strings for YAML serialization
                def convert_paths(obj: Any) -> Any:
                    if isinstance(obj, Path):
                        return str(obj)
                    elif isinstance(obj, dict):
                        return {k: convert_paths(v) for k, v in obj.items()}
                    elif isinstance(obj, list):
                        return [convert_paths(item) for item in obj]
                    return obj
                
                serializable_data = convert_paths(config_data)
                console.print(yaml.dump(serializable_data, default_flow_style=False))
            except ImportError:
                console.print("[red]PyYAML not installed. Use --format json instead.[/red]")
                return
                
        else:  # table format
            _show_config_table(config_data)
            
    except ConfigurationError as e:
        console.print(f"[red]Configuration error: {e}[/red]")
        raise SystemExit(1)


@config.command
def set(
    key: Annotated[str, cyclopts.Parameter(help="Configuration key")],
    value: Annotated[str, cyclopts.Parameter(help="Configuration value")],
    *,
    type: Annotated[
        str,
        cyclopts.Parameter(help="Value type (choices: string, int, float, bool, path)"),
    ] = "string",
) -> None:
    """Set a global configuration value."""
    # Validate type parameter
    if type not in ["string", "int", "float", "bool", "path"]:
        console.print(f"[red]Invalid type: {type}. Valid choices: string, int, float, bool, path[/red]")
        raise SystemExit(1)
        
    try:
        config_service = ConfigService()
        
        # Convert value based on type
        converted_value: Any = value
        if type == "int":
            converted_value = int(value)
        elif type == "float":
            converted_value = float(value)
        elif type == "bool":
            converted_value = value.lower() in ("true", "yes", "1", "on")
        elif type == "path":
            converted_value = Path(value)
        
        config_service.set_global_setting(key, converted_value)
        console.print(f"[green]Set {key} = {converted_value}[/green]")
        
    except (ValueError, ConfigurationError) as e:
        console.print(f"[red]Error setting configuration: {e}[/red]")
        raise SystemExit(1)


@config.command
def get(
    key: Annotated[str, cyclopts.Parameter(help="Configuration key")]
) -> None:
    """Get a configuration value."""
    try:
        config_service = ConfigService()
        value = config_service.get_global_setting(key)
        
        if value is None:
            console.print(f"[yellow]Configuration key '{key}' not found[/yellow]")
        else:
            console.print(f"{key} = {value}")
            
    except ConfigurationError as e:
        console.print(f"[red]Configuration error: {e}[/red]")
        raise SystemExit(1)


@config.command
def reset() -> None:
    """Reset global configuration to defaults."""
    try:
        import questionary
        
        if not questionary.confirm(
            "This will reset all global configuration to defaults. Continue?"
        ).ask():
            return
            
    except KeyboardInterrupt:
        console.print("\n[yellow]Operation cancelled[/yellow]")
        return
        
    try:
        config_service = ConfigService()
        config_service.reset_global_config()
        console.print("[green]Global configuration reset to defaults[/green]")
        
    except ConfigurationError as e:
        console.print(f"[red]Error resetting configuration: {e}[/red]")
        raise SystemExit(1)


@config.command
def backup(
    *,
    output: Annotated[
        Path | None, cyclopts.Parameter(help="Output path for backup file")
    ] = None,
) -> None:
    """Create a backup of the current configuration."""
    try:
        config_service = ConfigService()
        
        if output:
            import shutil
            files = config_service.list_config_files()
            if files["global"] is None:
                console.print("[yellow]No global configuration to backup[/yellow]")
                return
            
            shutil.copy2(files["global"], output)
            console.print(f"[green]Configuration backed up to {output}[/green]")
        else:
            backup_path = config_service.backup_global_config()
            console.print(f"[green]Configuration backed up to {backup_path}[/green]")
            
    except ConfigurationError as e:
        console.print(f"[red]Error backing up configuration: {e}[/red]")
        raise SystemExit(1)


@config.command
def files() -> None:
    """List configuration file locations."""
    try:
        config_service = ConfigService()
        files = config_service.list_config_files()
        
        console.print("[bold]Configuration Files:[/bold]")
        
        for config_type, file_path in files.items():
            status = "[green]exists[/green]" if file_path and file_path.exists() else "[red]not found[/red]"
            path_str = str(file_path) if file_path else "N/A"
            console.print(f"  {config_type.capitalize()}: {path_str} ({status})")
            
    except ConfigurationError as e:
        console.print(f"[red]Configuration error: {e}[/red]")
        raise SystemExit(1)


@config.command
def migrate(
    *,
    dry_run: Annotated[
        bool, cyclopts.Parameter(help="Show what would be migrated without making changes")
    ] = True,
    force: Annotated[
        bool, cyclopts.Parameter(help="Force migration even if it may cause conflicts")
    ] = False,
) -> None:
    """Migrate worktrees to new path structure."""
    import asyncio
    from ..services.git import GitService
    from ..utils.paths import migrate_legacy_worktree_path, get_repo_name_from_path, get_repo_name_from_git_remote
    import shutil
    from pathlib import Path
    
    async def migrate_worktrees():
        try:
            config_service = ConfigService()
            
            # Get current project root
            from ..utils.paths import find_project_root
            project_root = find_project_root()
            if project_root is None:
                console.print("[red]Not in a git repository. Cannot migrate worktrees.[/red]")
                return
            
            git_service = GitService(project_root)
            worktrees = await git_service.list_worktrees()
            
            # Get effective settings
            settings = config_service.get_effective_worktree_settings(project_root)
            repo_name = get_repo_name_from_git_remote(project_root) or get_repo_name_from_path(project_root)
            
            legacy_worktrees = []
            for worktree in worktrees:
                # Check if this is a legacy worktree (not using the new v2 structure)
                if (worktree.worktree_config_version != "v2" or 
                    not str(worktree.path).startswith(str(settings["worktrees_base_dir"]))):
                    
                    # Calculate what the new path should be
                    new_path = migrate_legacy_worktree_path(
                        worktree.path,
                        repo_name,
                        worktree.branch,
                        settings["worktrees_base_dir"],
                        settings["worktree_branch_prefix"],
                        settings["worktree_dir_pattern"]
                    )
                    
                    legacy_worktrees.append((worktree, new_path))
            
            if not legacy_worktrees:
                console.print("[green]No legacy worktrees found. All worktrees are using the current path structure.[/green]")
                return
            
            # Show what will be migrated
            console.print(f"[bold]Found {len(legacy_worktrees)} legacy worktree(s) to migrate:[/bold]")
            
            from rich.table import Table
            table = Table(title="Migration Plan")
            table.add_column("Worktree", style="cyan")
            table.add_column("Current Path", style="yellow")
            table.add_column("New Path", style="green")
            table.add_column("Status", style="magenta")
            
            for worktree, new_path in legacy_worktrees:
                # Check if new path already exists
                status = "✓ Ready" if not new_path.exists() else "⚠ Conflict"
                if force and new_path.exists():
                    status = "🔥 Force"
                    
                table.add_row(
                    worktree.name,
                    str(worktree.path),
                    str(new_path),
                    status
                )
            
            console.print(table)
            
            if dry_run:
                console.print("\n[yellow]This is a dry run. Use --dry-run=false to perform the actual migration.[/yellow]")
                console.print("[yellow]Use --force to overwrite existing directories at target locations.[/yellow]")
                return
            
            # Confirm migration
            try:
                import questionary
                
                if not questionary.confirm(
                    f"Migrate {len(legacy_worktrees)} worktree(s) to new path structure?"
                ).ask():
                    console.print("[yellow]Migration cancelled.[/yellow]")
                    return
                    
            except (KeyboardInterrupt, EOFError):
                console.print("\n[yellow]Migration cancelled.[/yellow]")
                return
            
            # Perform migration
            migrated_count = 0
            failed_count = 0
            
            for worktree, new_path in legacy_worktrees:
                console.print(f"\n→ Migrating {worktree.name}...")
                
                try:
                    # Check for conflicts
                    if new_path.exists():
                        if not force:
                            console.print(f"[red]  ✗ Target path exists: {new_path}[/red]")
                            console.print("    Use --force to overwrite existing directories")
                            failed_count += 1
                            continue
                        else:
                            console.print(f"[yellow]  ⚠ Removing existing target: {new_path}[/yellow]")
                            shutil.rmtree(new_path)
                    
                    # Create target directory parent
                    new_path.parent.mkdir(parents=True, exist_ok=True)
                    
                    # Move the worktree directory
                    shutil.move(str(worktree.path), str(new_path))
                    
                    # Update git worktree path
                    try:
                        from ..utils.shell import run_command_async
                        result = await run_command_async([
                            "git", "worktree", "move", str(new_path), str(new_path)
                        ], cwd=project_root)
                        # This command is redundant but ensures git knows about the move
                    except Exception:
                        # If git worktree move fails, we may need to re-add the worktree
                        console.print("[yellow]  ⚠ Git worktree move failed, trying to repair...[/yellow]")
                        try:
                            # Remove the worktree from git's tracking and re-add
                            await run_command_async([
                                "git", "worktree", "remove", "--force", str(worktree.path)
                            ], cwd=project_root)
                            
                            await run_command_async([
                                "git", "worktree", "add", str(new_path), worktree.branch
                            ], cwd=project_root)
                        except Exception as repair_error:
                            console.print(f"[red]  ✗ Failed to repair git worktree: {repair_error}[/red]")
                            # Move directory back
                            if worktree.path.parent.exists():
                                shutil.move(str(new_path), str(worktree.path))
                            failed_count += 1
                            continue
                    
                    console.print(f"[green]  ✓ Migrated to: {new_path}[/green]")
                    migrated_count += 1
                    
                except Exception as e:
                    console.print(f"[red]  ✗ Migration failed: {e}[/red]")
                    failed_count += 1
            
            # Summary
            console.print(f"\n[bold]Migration Summary:[/bold]")
            if migrated_count > 0:
                console.print(f"[green]✓ Successfully migrated: {migrated_count} worktree(s)[/green]")
            if failed_count > 0:
                console.print(f"[red]✗ Failed to migrate: {failed_count} worktree(s)[/red]")
                console.print("[yellow]Failed migrations may require manual intervention.[/yellow]")
            
            if migrated_count > 0:
                console.print("\n[green]Migration completed! Your worktrees now use the new path structure.[/green]")
                console.print("Use 'ai-sbx worktree list' to verify the migration.")
        
        except Exception as e:
            console.print(f"[red]Migration error: {e}[/red]")
            raise SystemExit(1)
    
    # Run the async migration function
    asyncio.run(migrate_worktrees())


def _show_config_table(config_data: dict[str, Any]) -> None:
    """Display configuration in table format."""
    from rich.table import Table
    from rich.panel import Panel
    
    # Global configuration
    if "global" in config_data:
        global_config = config_data["global"]
        
        table = Table(title="Global Configuration", show_header=True)
        table.add_column("Setting", style="cyan")
        table.add_column("Value", style="yellow")
        
        # Worktree settings
        table.add_row("worktrees_base_dir", str(global_config["worktrees_base_dir"]))
        table.add_row("worktree_branch_prefix", global_config["worktree_branch_prefix"])
        table.add_row("worktree_dir_pattern", global_config["worktree_dir_pattern"])
        
        # General settings
        table.add_row("preferred_ide", global_config["preferred_ide"])
        table.add_row("shell_completions", str(global_config["shell_completions"]))
        table.add_row("colored_output", str(global_config["colored_output"]))
        table.add_row("auto_lint", str(global_config["auto_lint"]))
        table.add_row("auto_format", str(global_config["auto_format"]))
        table.add_row("pre_commit_hooks", str(global_config["pre_commit_hooks"]))
        
        console.print(table)
    
    # Project configuration
    if "project" in config_data and config_data["project"]:
        project_config = config_data["project"]
        
        table = Table(title="Project Configuration", show_header=True)
        table.add_column("Setting", style="cyan")
        table.add_column("Value", style="green")
        
        table.add_row("project_name", project_config["project_name"])
        table.add_row("project_dir", str(project_config["project_dir"]))
        table.add_row("preferred_ide", project_config["preferred_ide"])
        
        # Show overrides if they exist
        if project_config.get("worktrees_base_dir"):
            table.add_row("worktrees_base_dir", str(project_config["worktrees_base_dir"]))
        if project_config.get("worktree_branch_prefix"):
            table.add_row("worktree_branch_prefix", project_config["worktree_branch_prefix"])
        if project_config.get("worktree_dir_pattern"):
            table.add_row("worktree_dir_pattern", project_config["worktree_dir_pattern"])
        
        console.print(table)
    else:
        console.print(Panel("[yellow]No project configuration found[/yellow]", title="Project Configuration"))
    
    # Effective worktree settings
    if "effective_worktree_settings" in config_data:
        settings = config_data["effective_worktree_settings"]
        
        table = Table(title="Effective Worktree Settings", show_header=True)
        table.add_column("Setting", style="cyan")
        table.add_column("Value", style="magenta")
        
        for key, value in settings.items():
            table.add_row(key, str(value))
        
        console.print(table)


@config.command
def show_templates() -> None:
    """Show template installation status and location."""
    try:
        config_service = ConfigService()
        global_config = config_service.get_global_config()
        
        console.print_header("Template Configuration")
        console.print_info(f"OS: {global_config.detected_os}")
        console.print_info(f"Architecture: {global_config.detected_arch}")
        console.print_info(f"Templates Directory: {global_config.templates_dir}")
        console.print_info(f"Templates Installed: {'✓' if global_config.templates_installed else '✗'}")
        
        if global_config.templates_version:
            console.print_info(f"Templates Version: {global_config.templates_version}")
        
        if global_config.templates_installed and global_config.templates_dir.exists():
            # List installed templates
            templates = list(global_config.templates_dir.glob("*.yaml"))
            if templates:
                console.print_info("\nInstalled templates:")
                for template in templates:
                    console.print_info(f"  ✓ {template.name}")
                    
                # Check if key template exists
                base_template = global_config.templates_dir / "docker-compose.base.yaml"
                if base_template.exists():
                    console.print_success("Required docker-compose.base.yaml template found")
                else:
                    console.print_error("Missing required docker-compose.base.yaml template")
            else:
                console.print_warning("Templates directory exists but contains no YAML files")
        elif global_config.templates_installed:
            console.print_error("Templates marked as installed but directory does not exist")
            console.print_info("Run 'ai-sbx install' to reinstall templates")
        else:
            console.print_warning("Templates not installed. Run 'ai-sbx install' to install them.")
            
    except Exception as e:
        console.print_error(f"Failed to show template status: {e}")


@config.command
def set_templates_dir(
    path: Annotated[Path, cyclopts.Parameter(help="New templates directory path")]
) -> None:
    """Change templates directory location."""
    try:
        config_service = ConfigService()
        global_config = config_service.get_global_config()
        
        # Expand and resolve the path
        new_path = path.expanduser().resolve()
        old_path = global_config.templates_dir
        
        console.print_info(f"Current templates directory: {old_path}")
        console.print_info(f"New templates directory: {new_path}")
        
        # Update configuration
        global_config.templates_dir = new_path
        
        # Ask user if they want to move existing templates
        if old_path.exists() and any(old_path.glob("*.yaml")):
            if console.confirm(f"Move templates from {old_path} to {new_path}?", default=True):
                try:
                    # Ensure target directory exists
                    new_path.mkdir(parents=True, exist_ok=True)
                    
                    # Move template files
                    moved_count = 0
                    for template in old_path.glob("*.yaml"):
                        target = new_path / template.name
                        if target.exists():
                            if console.confirm(f"Overwrite existing {template.name}?", default=False):
                                template.replace(target)
                                moved_count += 1
                        else:
                            template.replace(target)
                            moved_count += 1
                    
                    console.print_success(f"Moved {moved_count} template files")
                    
                    # Clean up old directory if empty
                    try:
                        if not any(old_path.iterdir()):
                            old_path.rmdir()
                            console.print_info("Removed empty old templates directory")
                    except OSError:
                        pass  # Directory not empty or other issue
                        
                except Exception as e:
                    console.print_error(f"Failed to move templates: {e}")
                    console.print_info("Templates directory updated but files were not moved")
            else:
                console.print_info("Templates directory updated but files were not moved")
                console.print_info(f"You can manually move files from {old_path} to {new_path}")
        
        # Save updated configuration
        config_service.save_global_config(global_config)
        console.print_success(f"Templates directory updated to: {new_path}")
        
        # If templates were previously installed, mark them as needing reinstall
        if global_config.templates_installed and not (new_path / "docker-compose.base.yaml").exists():
            global_config.templates_installed = False
            config_service.save_global_config(global_config)
            console.print_warning("Templates marked as not installed due to missing files")
            console.print_info("Run 'ai-sbx install' to reinstall templates in the new location")
            
    except Exception as e:
        console.print_error(f"Failed to set templates directory: {e}")