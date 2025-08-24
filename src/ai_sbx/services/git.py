"""Git operations service."""

from __future__ import annotations

import contextlib
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

import git
from git import Repo
from git.exc import GitCommandError

from ..exceptions import WorktreeError
from ..models.worktree import WorktreeConfig, WorktreeCreateRequest, WorktreeStatus
from ..utils.paths import generate_worktree_path, generate_worktree_path_v2, get_repo_name_from_path, get_repo_name_from_git_remote, parse_branch_to_path
from ..utils.shell import run_command_async
from .config import ConfigService
from .system import SystemService


class GitService:
    """Git operations service for worktree management."""

    def __init__(self, repo_path: Path | None = None) -> None:
        """Initialize with repository path."""
        if repo_path is None:
            repo_path = Path.cwd()

        try:
            self.repo = Repo(repo_path)
        except git.exc.InvalidGitRepositoryError as e:
            raise WorktreeError(
                f"Not a git repository: {repo_path}", details={"path": str(repo_path)}
            ) from e

        self.repo_path = Path(self.repo.working_dir)
        self.system_service = SystemService()
        self.config_service = ConfigService()

    async def create_worktree(self, request: WorktreeCreateRequest) -> WorktreeConfig:
        """Create a new git worktree."""
        # Get configuration settings
        worktree_settings = self.config_service.get_effective_worktree_settings(self.repo_path)
        
        # Use provided prefix or fall back to configuration
        branch_prefix = request.branch_prefix or worktree_settings["worktree_branch_prefix"]
        
        # Generate branch name with prefix
        branch_name = request.generate_branch_name(branch_prefix)
        
        # Get repository name for path generation
        repo_name = get_repo_name_from_git_remote(self.repo_path) or get_repo_name_from_path(self.repo_path)
        
        # Determine which path strategy to use
        if request.use_new_path_strategy:
            worktree_path = generate_worktree_path_v2(
                repo_name=repo_name,
                branch=branch_name,
                base_dir=worktree_settings["worktrees_base_dir"],
                branch_prefix=branch_prefix,
                dir_pattern=worktree_settings["worktree_dir_pattern"]
            )
            worktree_name = worktree_path.name  # Use directory name as worktree name
        else:
            # Legacy path generation for backward compatibility
            worktree_name = request.generate_worktree_name(branch_prefix)
            worktree_path = generate_worktree_path(self.repo_path, worktree_name)

        # Check if branch already exists
        try:
            existing_branch = self.repo.heads[branch_name]
            if existing_branch:
                raise WorktreeError(
                    f"Branch '{branch_name}' already exists",
                    branch_name=branch_name,
                )
        except IndexError:
            # Branch doesn't exist, which is what we want
            pass

        # Check if worktree path already exists
        if worktree_path.exists():
            raise WorktreeError(
                f"Worktree path already exists: {worktree_path}",
                worktree_name=worktree_name,
            )

        try:
            # Create worktree with new branch
            result = await run_command_async(
                [
                    "git",
                    "worktree",
                    "add",
                    "-b",
                    branch_name,
                    str(worktree_path),
                    request.base_branch,
                ],
                cwd=self.repo_path,
            )

            result.check()

            # Get commit hash of the new branch
            commit_hash = self.repo.heads[branch_name].commit.hexsha

            # Extract branch without prefix for storage
            branch_without_prefix = parse_branch_to_path(branch_name, branch_prefix)
            
            config = WorktreeConfig(
                name=worktree_name,
                path=worktree_path,
                branch=branch_name,
                description=request.description,
                created_at=datetime.now(),
                last_modified=datetime.now(),
                status=WorktreeStatus.ACTIVE,
                commit_hash=commit_hash,
                is_clean=True,
                unpushed_commits=0,
                uncommitted_changes=0,
                repo_name=repo_name,
                branch_without_prefix=branch_without_prefix,
                worktree_config_version="v2" if request.use_new_path_strategy else "v1",
            )

            # Initialize worktree if requested
            if request.auto_initialize:
                await self._initialize_worktree(config, request.template_path)

            # Create task folder structure
            await self._create_task_structure(config, request)

            return config

        except GitCommandError as e:
            raise WorktreeError(
                f"Failed to create worktree: {e}",
                worktree_name=worktree_name,
                branch_name=branch_name,
                details={"git_error": str(e)},
            ) from e

    async def list_worktrees(self) -> list[WorktreeConfig]:
        """List all git worktrees with status."""
        try:
            result = await run_command_async(
                ["git", "worktree", "list", "--porcelain"], cwd=self.repo_path
            )

            result.check()

            worktrees = []
            current_worktree = {}

            for line in result.stdout.strip().split("\n"):
                if not line:
                    if current_worktree:
                        worktree = await self._parse_worktree_info(current_worktree)
                        if worktree:
                            worktrees.append(worktree)
                        current_worktree = {}
                    continue

                if line.startswith("worktree "):
                    current_worktree["path"] = line[9:]  # Remove 'worktree ' prefix
                elif line.startswith("HEAD "):
                    current_worktree["head"] = line[5:]  # Remove 'HEAD ' prefix
                elif line.startswith("branch "):
                    current_worktree["branch"] = line[7:]  # Remove 'branch ' prefix
                elif line == "bare":
                    current_worktree["bare"] = True
                elif line == "detached":
                    current_worktree["detached"] = True
                elif line.startswith("prunable "):
                    current_worktree["prunable"] = line[9:]  # Remove 'prunable ' prefix

            # Handle last worktree
            if current_worktree:
                worktree = await self._parse_worktree_info(current_worktree)
                if worktree:
                    worktrees.append(worktree)

            return worktrees

        except GitCommandError as e:
            raise WorktreeError(
                f"Failed to list worktrees: {e}",
                details={"git_error": str(e)},
            ) from e

    async def remove_worktree(
        self,
        name_or_path: str,
        remove_branch: bool = False,
        force: bool = False,
    ) -> None:
        """Remove a git worktree and optionally its branch."""
        worktrees = await self.list_worktrees()

        # Find worktree by name or path
        target_worktree = None
        for wt in worktrees:
            if wt.name == name_or_path or str(wt.path) == name_or_path:
                target_worktree = wt
                break
            # Also try partial name matching
            if name_or_path in wt.name or name_or_path in wt.branch:
                target_worktree = wt
                break

        if target_worktree is None:
            raise WorktreeError(
                f"Worktree not found: {name_or_path}",
                worktree_name=name_or_path,
            )

        # Don't allow removal of main worktree
        if target_worktree.path == self.repo_path:
            raise WorktreeError(
                "Cannot remove main worktree",
                worktree_name=target_worktree.name,
            )

        try:
            # Remove worktree
            cmd = ["git", "worktree", "remove", str(target_worktree.path)]
            if force:
                cmd.append("--force")

            result = await run_command_async(cmd, cwd=self.repo_path)
            result.check()

            # Remove branch if requested
            if remove_branch and target_worktree.branch:
                with contextlib.suppress(Exception):
                    # Branch removal failed, but worktree was removed successfully
                    # This is not critical, so we continue
                    await run_command_async(
                        ["git", "branch", "-D", target_worktree.branch],
                        cwd=self.repo_path,
                    )

        except GitCommandError as e:
            raise WorktreeError(
                f"Failed to remove worktree '{target_worktree.name}': {e}",
                worktree_name=target_worktree.name,
                details={"git_error": str(e)},
            ) from e

    async def get_worktree_status(self, worktree_path: Path) -> dict[str, any]:
        """Get detailed status for a specific worktree."""
        try:
            # Get git status
            status_result = await run_command_async(
                ["git", "status", "--porcelain=v1"], cwd=worktree_path
            )

            # Count uncommitted changes
            uncommitted_changes = len(
                [
                    line
                    for line in status_result.stdout.strip().split("\n")
                    if line and not line.startswith("??")  # Exclude untracked files
                ]
            )

            # Get unpushed commits
            try:
                unpushed_result = await run_command_async(
                    ["git", "rev-list", "--count", "@{u}..HEAD"], cwd=worktree_path
                )
                unpushed_commits = (
                    int(unpushed_result.stdout.strip())
                    if unpushed_result.stdout.strip()
                    else 0
                )
            except Exception:
                # No upstream branch or other error
                unpushed_commits = 0

            # Get current commit
            commit_result = await run_command_async(
                ["git", "rev-parse", "HEAD"], cwd=worktree_path
            )
            commit_hash = commit_result.stdout.strip()

            return {
                "is_clean": uncommitted_changes == 0,
                "uncommitted_changes": uncommitted_changes,
                "unpushed_commits": unpushed_commits,
                "commit_hash": commit_hash,
            }

        except Exception:
            # If we can't get status, assume it's not clean
            return {
                "is_clean": False,
                "uncommitted_changes": 0,
                "unpushed_commits": 0,
                "commit_hash": None,
            }

    async def _parse_worktree_info(
        self, info: dict[str, any]
    ) -> WorktreeConfig | None:
        """Parse worktree info from git worktree list output."""
        path_str = info.get("path")
        if not path_str:
            return None

        worktree_path = Path(path_str)

        # Skip if this is the main repository
        if worktree_path == self.repo_path:
            return None

        # Generate name from path
        name = worktree_path.name

        # Determine branch
        branch = (
            info.get("branch", "").replace("refs/heads/", "")
            if "branch" in info
            else None
        )
        if not branch and not info.get("detached"):
            # Try to get branch from HEAD
            branch = info.get("head", "").replace("refs/heads/", "")

        # Determine status
        if info.get("bare"):
            status = WorktreeStatus.BARE
        elif info.get("detached"):
            status = WorktreeStatus.DETACHED
        elif info.get("prunable"):
            status = WorktreeStatus.PRUNABLE
        elif worktree_path.exists():
            status = WorktreeStatus.ACTIVE
        else:
            status = WorktreeStatus.INACTIVE

        # Get additional status if worktree is active
        detailed_status = {}
        if status == WorktreeStatus.ACTIVE and worktree_path.exists():
            detailed_status = await self.get_worktree_status(worktree_path)

        # Try to extract creation time from git log (if available)
        created_at = datetime.now()  # Default to now
        try:
            if branch:
                create_result = await run_command_async(
                    ["git", "log", "--format=%ct", "-1", branch], cwd=self.repo_path
                )
                if create_result.success and create_result.stdout.strip():
                    timestamp = int(create_result.stdout.strip())
                    created_at = datetime.fromtimestamp(timestamp)
        except Exception:
            # Failed to get creation time, use default
            pass

        return WorktreeConfig(
            name=name,
            path=worktree_path,
            branch=branch or "unknown",
            description=None,  # We don't store descriptions in git
            created_at=created_at,
            last_modified=datetime.now(),
            status=status,
            commit_hash=detailed_status.get("commit_hash"),
            is_clean=detailed_status.get("is_clean", True),
            unpushed_commits=detailed_status.get("unpushed_commits", 0),
            uncommitted_changes=detailed_status.get("uncommitted_changes", 0),
        )

    async def _initialize_worktree(
        self,
        worktree: WorktreeConfig,
        template_path: Path | None = None,
    ) -> None:
        """Initialize a new worktree with template files."""
        if template_path and template_path.exists():
            # Copy template files

            for item in template_path.iterdir():
                dest_path = worktree.path / item.name
                if item.is_file():
                    shutil.copy2(item, dest_path)
                elif item.is_dir():
                    shutil.copytree(item, dest_path, dirs_exist_ok=True)

        # Create basic .gitignore if it doesn't exist
        gitignore_path = worktree.path / ".gitignore"
        if not gitignore_path.exists():
            gitignore_content = """# AI Agents Sandbox
.ai_agents_sandbox/
*.log
*.tmp
.env.local
.env.*.local
"""
            gitignore_path.write_text(gitignore_content)
            
        # Copy secure files from main repository if they exist
        await self.get_secure_files(self.repo_path, worktree.path)
        
        # Create devcontainer.json with dynamic template paths (after copying files)
        await self._create_devcontainer_json(worktree.path)

    async def _create_devcontainer_json(self, worktree_path: Path) -> None:
        """Create devcontainer.json with dynamic template paths."""
        try:
            # Load configuration to get template path
            config_service = ConfigService()
            global_config = config_service.get_global_config()
            
            # Check if templates are installed
            if not global_config.templates_installed:
                raise WorktreeError(
                    "Docker Compose templates not installed. Run 'ai-sbx install' first."
                )
            
            # Get template path
            base_template = global_config.templates_dir / "docker-compose.base.yaml"
            
            if not base_template.exists():
                raise WorktreeError(
                    f"Template not found at {base_template}. Run 'ai-sbx install' to fix."
                )
            
            # Generate devcontainer.json
            devcontainer_config = {
                "name": "${localWorkspaceFolderBasename} - Claude Code Sandbox",
                "dockerComposeFile": [
                    "local.project.yaml",
                    str(base_template.expanduser()),  # Expand ~ to full path
                    "override.user.yaml"
                ],
                "service": "devcontainer",
                "workspaceFolder": "/workspace",
                "shutdownAction": "stopCompose",
                "containerUser": "claude",
                "updateRemoteUserUID": False,
                "initializeCommand": ".devcontainer/init-project.sh \"${localWorkspaceFolder}\"",
                "postCreateCommand": "/home/claude/scripts/non-root-post-create.sh",
                "containerEnv": {
                    "TERM": "xterm-256color",
                    "COLORTERM": "truecolor"
                },
                "remoteEnv": {
                    "NODE_OPTIONS": "--max-old-space-size=4096",
                    "CLAUDE_CONFIG_DIR": "/home/claude/.claude",
                    "POWERLEVEL9K_DISABLE_GITSTATUS": "true"
                }
            }
            
            # Ensure .devcontainer directory exists
            devcontainer_dir = worktree_path / ".devcontainer"
            devcontainer_dir.mkdir(exist_ok=True)
            
            # Write devcontainer.json (overwrite any existing version)
            devcontainer_json_path = devcontainer_dir / "devcontainer.json"
            with open(devcontainer_json_path, "w") as f:
                json.dump(devcontainer_config, f, indent=2)
                
            print(f"Created devcontainer.json with template path: {base_template}")
            
            # Create/update Dockerfile with correct image tag
            dockerfile_template = global_config.templates_dir / "Dockerfile"
            if dockerfile_template.exists():
                dockerfile_path = devcontainer_dir / "Dockerfile"
                with open(dockerfile_template, "r") as src:
                    dockerfile_content = src.read()
                with open(dockerfile_path, "w") as dst:
                    dst.write(dockerfile_content)
                print(f"Created Dockerfile using template: {dockerfile_template}")
            else:
                print(f"Warning: Dockerfile template not found at {dockerfile_template}")
                
        except Exception as e:
            # Don't fail worktree creation if devcontainer.json creation fails
            # Just log the error and continue
            print(f"Warning: Failed to create devcontainer.json: {e}")

    def is_valid_branch_name(self, name: str) -> bool:
        """Check if a branch name is valid according to git rules."""
        # Git branch name rules
        if not name or name.startswith("-") or name.endswith(".") or ".." in name:
            return False

        # Check for invalid characters
        invalid_chars = ["~", "^", ":", "\\", "*", "?", "[", " ", "\t", "\n"]
        if any(char in name for char in invalid_chars):
            return False

        # Check for control characters
        return not any(ord(char) < 32 for char in name)

    def sanitize_branch_name(self, description: str) -> str:
        """Create a valid git branch name from a description."""
        # Convert to lowercase and replace spaces/special chars with hyphens
        name = re.sub(r"[^\w\s-]", "", description.lower())
        name = re.sub(r"[-\s]+", "-", name)
        name = name.strip("-")

        # Limit length
        name = name[:50]

        # Ensure it starts with a letter/number
        if not name or not name[0].isalnum():
            name = f"task-{name}" if name else "task"

        return name

    async def _create_task_structure(self, worktree: WorktreeConfig, request: WorktreeCreateRequest) -> None:
        """Create task folder structure with requirements file."""
        try:
            # Create task directory
            task_dir = worktree.path / "tasks" / worktree.branch
            task_dir.mkdir(parents=True, exist_ok=True)
            
            # Create initial requirements file
            requirements_file = task_dir / "initial_requirements.md"
            if not requirements_file.exists():
                requirements_content = self._generate_requirements_template(
                    request.description, worktree.branch
                )
                requirements_file.write_text(requirements_content)
            
            # Create .ai_agents_sandbox directories if they don't exist
            ai_sbx_dir = worktree.path / ".ai_agents_sandbox"
            for subdir in ["logs", "notifications", "projects"]:
                subdir_path = ai_sbx_dir / subdir
                subdir_path.mkdir(parents=True, exist_ok=True)
                
        except Exception as e:
            # Task structure creation is not critical, log but don't fail
            import logging
            logger = logging.getLogger(__name__)
            logger.warning(f"Failed to create task structure: {e}")

    def _generate_requirements_template(self, description: str, branch_name: str) -> str:
        """Generate initial requirements file template."""
        return f"""# Task: {description}

## Task ID: {branch_name}

## Created: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}

## Initial Requirements

[Describe the task requirements here]

## Acceptance Criteria

- [ ] Criteria 1
- [ ] Criteria 2
- [ ] Criteria 3

## Technical Approach

[Describe the technical approach]

## Notes

[Additional notes]
"""

    async def detect_docker_environment(self, worktree_path: Path) -> dict[str, any]:
        """Detect Docker environment and container status."""
        docker_info = {
            "has_devcontainer": False,
            "has_docker_compose": False,
            "containers_running": False,
            "devcontainer_config": None,
            "compose_services": [],
        }
        
        try:
            # Check for devcontainer configuration
            devcontainer_json = worktree_path / ".devcontainer" / "devcontainer.json"
            if devcontainer_json.exists():
                docker_info["has_devcontainer"] = True
                try:
                    import json
                    docker_info["devcontainer_config"] = json.loads(devcontainer_json.read_text())
                except Exception:
                    pass
            
            # Check for docker-compose files
            compose_files = [
                "docker-compose.yml",
                "docker-compose.yaml", 
                "docker-compose.dev.yml",
                "docker-compose.dev.yaml",
                ".devcontainer/docker-compose.yml",
                ".devcontainer/docker-compose.yaml",
            ]
            
            for compose_file in compose_files:
                compose_path = worktree_path / compose_file
                if compose_path.exists():
                    docker_info["has_docker_compose"] = True
                    
                    # Try to get service names
                    try:
                        import yaml
                        compose_data = yaml.safe_load(compose_path.read_text())
                        if "services" in compose_data:
                            docker_info["compose_services"].extend(compose_data["services"].keys())
                    except Exception:
                        pass
                    break
            
            # Check if containers are running for this project
            if docker_info["has_docker_compose"]:
                project_name = worktree_path.name.lower().replace("_", "-")
                result = await run_command_async([
                    "docker", "compose", "ps", "-q"
                ], cwd=worktree_path)
                
                if result.success and result.stdout.strip():
                    docker_info["containers_running"] = True
                    
        except Exception as e:
            import logging
            logger = logging.getLogger(__name__)
            logger.debug(f"Failed to detect Docker environment: {e}")
            
        return docker_info

    async def get_secure_files(self, source_path: Path, target_path: Path) -> None:
        """Copy secure files that shouldn't be in git to the worktree."""
        secure_files = [
            ".devcontainer/secure.init.sh",
            ".devcontainer/.env.local",
            ".devcontainer/.user.env",
        ]
        
        for secure_file in secure_files:
            source_file = source_path / secure_file
            if source_file.exists():
                target_file = target_path / secure_file
                target_file.parent.mkdir(parents=True, exist_ok=True)
                
                try:
                    shutil.copy2(source_file, target_file)
                    # Preserve executable permissions
                    if source_file.stat().st_mode & 0o111:
                        target_file.chmod(target_file.stat().st_mode | 0o111)
                        
                    import logging
                    logger = logging.getLogger(__name__)
                    logger.info(f"Copied secure file: {secure_file}")
                except Exception as e:
                    import logging
                    logger = logging.getLogger(__name__)
                    logger.warning(f"Failed to copy secure file {secure_file}: {e}")

    async def cleanup_worktree_containers(self, worktree: WorktreeConfig) -> dict[str, any]:
        """Clean up Docker containers associated with a worktree."""
        cleanup_results = {
            "containers_stopped": 0,
            "containers_removed": 0,
            "volumes_removed": 0,
            "networks_removed": 0,
            "errors": [],
        }
        
        try:
            docker_info = await self.detect_docker_environment(worktree.path)
            
            if not docker_info["has_docker_compose"]:
                return cleanup_results
                
            # Stop and remove containers
            result = await run_command_async([
                "docker", "compose", "down", "-v", "--remove-orphans"
            ], cwd=worktree.path)
            
            if result.success:
                # Parse output for cleanup stats (basic implementation)
                cleanup_results["containers_stopped"] = 1  # Assume success
                cleanup_results["containers_removed"] = 1
            else:
                cleanup_results["errors"].append(f"Docker compose down failed: {result.stderr}")
                
        except Exception as e:
            cleanup_results["errors"].append(f"Container cleanup failed: {e}")
            
        return cleanup_results
