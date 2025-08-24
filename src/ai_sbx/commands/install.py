"""System installation command."""

from __future__ import annotations

import stat
from pathlib import Path

from ..services.config import ConfigService
from ..services.docker import DockerService
from ..services.system import SystemService
from ..utils.console import console
from ..utils.paths import find_project_root
from .build import _generate_build_config


async def install_command(
    *,
    skip_build: bool = False,
    skip_scripts: bool = False,
    verify: bool = True,
) -> int:
    """System-wide installation of ai-sbx commands and Docker images."""
    console.print_header("AI-SBX System Installation")

    try:
        # Find project root
        project_root = find_project_root()
        if not project_root:
            project_root = Path.cwd()
            console.print_warning("Not in a project directory, using current directory")

        console.print_info(f"Installation source: {project_root}")

        # Initialize services
        system_service = SystemService()
        docker_service = DockerService()
        config_service = ConfigService()

        installation_success = True

        # Install system commands (Python wrapper only - no more legacy bash scripts)
        if not skip_scripts:
            console.print_step("Installing Python CLI wrapper")
            try:
                # Create only the main ai-sbx Python wrapper
                script_results = {"ai-sbx": False}
                
                ai_sbx_wrapper = system_service._create_python_wrapper(project_root)
                target_file = system_service.user_bin_dir / "ai-sbx"
                
                try:
                    target_file.write_text(ai_sbx_wrapper)
                    target_file.chmod(target_file.stat().st_mode | stat.S_IEXEC)
                    script_results["ai-sbx"] = True
                    console.print_success("Installed ai-sbx Python wrapper")
                except Exception as e:
                    console.print_error(f"Failed to install ai-sbx wrapper: {e}")
                    installation_success = False

                if script_results["ai-sbx"]:
                    console.print_success("Python CLI wrapper installed successfully")
                    console.print_info(f"Location: {target_file}")
                else:
                    console.print_error("Failed to install Python CLI wrapper")
                    installation_success = False

            except Exception as e:
                console.print_error(f"CLI wrapper installation failed: {e}")
                installation_success = False
        else:
            console.print_info("Skipping CLI wrapper installation")

        # Install shell completions
        console.print_step("Installing shell completions")
        try:
            bash_result = await system_service.install_shell_completions(
                project_root, "bash"
            )
            if bash_result:
                console.print_success("Bash completions installed")
            else:
                console.print_warning("Bash completions installation failed")
        except Exception as e:
            console.print_warning(f"Shell completions installation failed: {e}")

        # Install templates
        try:
            template_result = await system_service.install_templates(
                project_root,
                config_service
            )
            if not template_result:
                console.print_error("Failed to install templates")
                installation_success = False
        except Exception as e:
            console.print_error(f"Template installation failed: {e}")
            installation_success = False

        # Build Docker images
        if not skip_build:
            console.print_step("Building Docker images")
            try:
                config = await _generate_build_config(project_root)

                results = await docker_service.build_all_images(
                    config=config,
                    image_tag="latest",
                    registry="ai-agents-sandbox",
                    force=False,  # Don't force rebuild during installation
                    max_parallel=2,  # Conservative parallelism for installation
                )

                successful_builds = sum(1 for r in results.values() if r.succeeded)
                failed_builds = sum(1 for r in results.values() if r.failed)

                if failed_builds > 0:
                    console.print_error(
                        f"{failed_builds} Docker images failed to build"
                    )
                    installation_success = False
                else:
                    console.print_success(
                        f"All {successful_builds} Docker images built successfully"
                    )

            except Exception as e:
                console.print_error(f"Docker image build failed: {e}")
                installation_success = False
        else:
            console.print_info("Skipping Docker image build")

        # Verify installation
        if verify:
            console.print_step("Verifying installation")
            try:
                verification_results = await system_service.verify_system_installation()

                successful_verifications = sum(
                    1 for success in verification_results.values() if success
                )
                total_verifications = len(verification_results)

                if successful_verifications == total_verifications:
                    console.print_success("System installation verified successfully")
                else:
                    failed_count = total_verifications - successful_verifications
                    console.print_warning(f"{failed_count} verification checks failed")
                    # Don't mark as failure - some checks are informational

            except Exception as e:
                console.print_warning(f"Installation verification failed: {e}")

        # Final status and next steps
        if installation_success:
            console.print_success("Installation completed successfully!")

            # Show PATH configuration instructions
            path_instructions = system_service.get_installation_instructions()
            console.print_header("PATH Configuration")
            
            import os
            path_dirs = os.environ.get("PATH", "").split(os.pathsep)
            user_bin_dir = str(system_service.user_bin_dir)
            
            if user_bin_dir not in path_dirs:
                console.print_warning("The ai-sbx command is not in your PATH")
                console.print_info("Add this line to your shell profile:")
                console.print_info(f'export PATH="$PATH:{user_bin_dir}"')
                console.print_info("")
                console.print_info("Shell profile locations:")
                console.print_info("- Bash: ~/.bashrc or ~/.bash_profile")
                console.print_info("- Zsh: ~/.zshrc")
                console.print_info("- Fish: ~/.config/fish/config.fish")
                console.print_info("")
                console.print_info("After updating your shell profile:")
                console.print_info("source ~/.bashrc  # or restart your terminal")
            else:
                console.print_success("ai-sbx command is already in your PATH")

            console.print_header("Next Steps")
            console.print_info("1. Verify installation: ai-sbx --version")
            console.print_info("2. Initialize a project: ai-sbx init [path]")
            console.print_info("3. Create worktrees: ai-sbx worktree create 'task description'")
            console.print_info("4. Connect to worktrees: ai-sbx worktree connect")
            console.print_info("5. Start notifications: ai-sbx notify")
            console.print_info("6. Build additional images: ai-sbx build")

            console.print_header("Usage Examples")
            console.print_info("# Initialize current directory as AI-SBX project")
            console.print_info("ai-sbx init")
            console.print_info("")
            console.print_info("# Create a new worktree for a task")
            console.print_info("ai-sbx worktree create 'implement user authentication'")
            console.print_info("")
            console.print_info("# Connect to existing worktree interactively")
            console.print_info("ai-sbx worktree connect")
            console.print_info("")
            console.print_info("# Remove worktrees with container cleanup")  
            console.print_info("ai-sbx worktree remove --interactive")
            console.print_info("")
            console.print_info("# Start notification watcher (in separate terminal)")
            console.print_info("ai-sbx notify")

            return 0
        else:
            console.print_error("Installation completed with errors")
            console.print_info("Some components may not work correctly")
            console.print_info("Review the error messages above and fix any issues")
            
            # Still show PATH info even if installation had errors
            path_instructions = system_service.get_installation_instructions()
            if "PATH Configuration" in path_instructions:
                console.print_header("PATH Configuration Required")
                import os
                path_dirs = os.environ.get("PATH", "").split(os.pathsep) 
                user_bin_dir = str(system_service.user_bin_dir)
                
                if user_bin_dir not in path_dirs:
                    console.print_info("To use ai-sbx commands, add this to your shell profile:")
                    console.print_info(f'export PATH="$PATH:{user_bin_dir}"')

            return 1

    except Exception as e:
        console.print_error(f"Installation failed: {e}")
        return 1
