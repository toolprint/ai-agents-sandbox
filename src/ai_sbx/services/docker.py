"""Docker operations service."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import docker
from docker.errors import BuildError, DockerException

from ..exceptions import DockerError
from ..models.docker import BuildResult, BuildStatus, DockerBuildConfig, DockerTarget
from ..utils.async_utils import gather_with_concurrency, run_in_executor
from ..utils.console import console
from ..utils.shell import run_command_async

if TYPE_CHECKING:
    from pathlib import Path


class DockerService:
    """Docker operations service for building images."""

    def __init__(self) -> None:
        """Initialize Docker service."""
        try:
            self.client = docker.from_env()
            # Test connection
            self.client.ping()
        except DockerException as e:
            raise DockerError(
                f"Cannot connect to Docker daemon: {e}",
                details={"docker_error": str(e)},
            ) from e

    async def build_image(
        self,
        target: DockerTarget,
        image_tag: str = "latest",
        registry: str = "ai-agents-sandbox",
        force: bool = False,
        progress_callback: callable | None = None,
    ) -> BuildResult:
        """Build a Docker image from target configuration."""
        start_time = asyncio.get_event_loop().time()
        full_name = f"{registry}/{target.name}:{image_tag}"

        # Check if image exists and skip if not forcing rebuild
        if not force:
            try:
                existing = await run_in_executor(self.client.images.get, full_name)
                if existing:
                    console.print_info(f"Image {full_name} already exists, skipping")
                    return BuildResult(
                        target_name=target.name,
                        status=BuildStatus.SKIPPED,
                        duration_seconds=0,
                        image_id=existing.id,
                    )
            except docker.errors.ImageNotFound:
                # Image doesn't exist, continue with build
                pass

        try:
            console.print_step(f"Building {target.name}")

            # Prepare build arguments
            build_args = {
                "IMAGE_TAG": image_tag,
                **target.args,
            }

            # Build with docker-py
            logs = []
            image = None

            def build_sync() -> tuple[Any, list[str]]:
                """Synchronous build function to run in executor."""
                nonlocal image
                build_logs = []

                try:
                    image, log_generator = self.client.images.build(
                        path=str(target.context),
                        dockerfile=str(target.dockerfile.relative_to(target.context)),
                        tag=full_name,
                        buildargs=build_args,
                        platform=target.platforms[0] if target.platforms else None,
                        rm=True,  # Remove intermediate containers
                        forcerm=True,  # Always remove intermediate containers
                    )

                    # Collect build logs
                    for log_line in log_generator:
                        if isinstance(log_line, dict) and "stream" in log_line:
                            line = log_line["stream"].strip()
                            if line:
                                build_logs.append(line)
                                if progress_callback:
                                    progress_callback(line)

                    return image, build_logs

                except BuildError as e:
                    error_logs = []
                    for log_line in e.build_log:
                        if isinstance(log_line, dict) and "stream" in log_line:
                            line = log_line["stream"].strip()
                            if line:
                                error_logs.append(line)

                    raise DockerError(
                        f"Build failed for {target.name}: {e}",
                        image_name=full_name,
                        details={
                            "build_args": build_args,
                            "build_logs": error_logs,
                        },
                    ) from e

            # Run build in executor to avoid blocking
            image, logs = await run_in_executor(build_sync)

            # Tag additional tags if specified
            for tag in target.tags:
                if tag != full_name:
                    await run_in_executor(image.tag, tag)

            duration = asyncio.get_event_loop().time() - start_time

            console.print_success(f"Built {target.name} in {duration:.1f}s")

            return BuildResult(
                target_name=target.name,
                status=BuildStatus.SUCCESS,
                duration_seconds=duration,
                image_id=image.id,
                build_logs=logs,
            )

        except DockerError:
            # Re-raise DockerError as-is
            raise
        except Exception as e:
            duration = asyncio.get_event_loop().time() - start_time

            console.print_error(f"Failed to build {target.name}: {e}")

            return BuildResult(
                target_name=target.name,
                status=BuildStatus.FAILED,
                duration_seconds=duration,
                error_message=str(e),
            )

    async def build_with_bake(
        self,
        bake_file: Path,
        targets: list[str] | None = None,
        variables: dict[str, str] | None = None,
        progress: bool = True,
    ) -> dict[str, BuildResult]:
        """Build images using docker buildx bake."""
        if not bake_file.exists():
            raise DockerError(
                f"Docker bake file not found: {bake_file}",
                details={"bake_file": str(bake_file)},
            )

        # Prepare command
        cmd = ["docker", "buildx", "bake", "-f", str(bake_file)]

        if progress:
            cmd.append("--progress=auto")

        # Add variables
        if variables:
            for key, value in variables.items():
                cmd.extend(["--set", f"*.args.{key}={value}"])

        # Add targets
        if targets:
            cmd.extend(targets)

        try:
            console.print_step("Running docker buildx bake")

            result = await run_command_async(cmd, cwd=bake_file.parent)
            result.check()

            console.print_success("Docker bake completed successfully")

            # Parse results (this is simplified - real implementation would parse output)
            build_results = {}
            target_names = targets or ["default"]

            for target_name in target_names:
                build_results[target_name] = BuildResult(
                    target_name=target_name,
                    status=BuildStatus.SUCCESS,
                    duration_seconds=0,  # Would need to parse from output
                    build_logs=result.stdout.split("\n"),
                )

            return build_results

        except Exception as e:
            console.print_error(f"Docker bake failed: {e}")

            # Return failed results
            build_results = {}
            target_names = targets or ["default"]

            for target_name in target_names:
                build_results[target_name] = BuildResult(
                    target_name=target_name,
                    status=BuildStatus.FAILED,
                    duration_seconds=0,
                    error_message=str(e),
                )

            return build_results

    async def build_all_images(
        self,
        config: DockerBuildConfig,
        image_tag: str = "latest",
        registry: str = "ai-agents-sandbox",
        force: bool = False,
        max_parallel: int = 3,
    ) -> dict[str, BuildResult]:
        """Build all images in dependency order with parallel execution."""
        console.print_header(
            "Building Docker Images", f"Registry: {registry}, Tag: {image_tag}"
        )

        try:
            # Get build order (dependency levels)
            build_levels = config.get_build_order()
            all_results = {}

            for level_index, level_targets in enumerate(build_levels, 1):
                console.print_step(
                    f"Building level {level_index}/{len(build_levels)} targets: {', '.join(level_targets)}"
                )

                # Build targets in this level in parallel
                tasks = []
                for target_name in level_targets:
                    target = config.targets[target_name]
                    task = self.build_image(
                        target=target,
                        image_tag=image_tag,
                        registry=registry,
                        force=force,
                    )
                    tasks.append(task)

                # Execute level tasks with concurrency limit
                level_results = await gather_with_concurrency(
                    *tasks,
                    limit=max_parallel,
                    return_exceptions=True,
                )

                # Process results
                for target_name, result in zip(level_targets, level_results, strict=False):
                    if isinstance(result, Exception):
                        all_results[target_name] = BuildResult(
                            target_name=target_name,
                            status=BuildStatus.FAILED,
                            duration_seconds=0,
                            error_message=str(result),
                        )
                    else:
                        all_results[target_name] = result

                # Check if any builds in this level failed
                failed_builds = [
                    name
                    for name, result in all_results.items()
                    if name in level_targets and result.status == BuildStatus.FAILED
                ]

                if failed_builds:
                    console.print_error(
                        f"Failed builds in level {level_index}: {', '.join(failed_builds)}"
                    )
                    # Continue with remaining levels, but mark dependent targets as failed
                    # This is simplified - a full implementation would handle dependencies better

            # Print summary
            successful = sum(
                1 for r in all_results.values() if r.status == BuildStatus.SUCCESS
            )
            failed = sum(
                1 for r in all_results.values() if r.status == BuildStatus.FAILED
            )
            skipped = sum(
                1 for r in all_results.values() if r.status == BuildStatus.SKIPPED
            )

            console.print_success(
                f"Build completed: {successful} successful, {skipped} skipped, {failed} failed"
            )

            if all_results:
                console.print_docker_build_results(
                    {
                        name: {
                            "status": result.status.value,
                            "duration_seconds": result.duration_seconds,
                            "image_id": result.image_id,
                            "error_message": result.error_message,
                        }
                        for name, result in all_results.items()
                    }
                )

            return all_results

        except Exception as e:
            console.print_error(f"Build process failed: {e}")
            raise DockerError(
                f"Failed to build images: {e}",
                details={"registry": registry, "tag": image_tag},
            ) from e

    async def verify_images_exist(self, image_names: list[str]) -> dict[str, bool]:
        """Verify that specified images exist locally."""
        results = {}

        for image_name in image_names:
            try:
                await run_in_executor(self.client.images.get, image_name)
                results[image_name] = True
            except docker.errors.ImageNotFound:
                results[image_name] = False
            except Exception as e:
                console.print_warning(f"Error checking image {image_name}: {e}")
                results[image_name] = False

        return results

    async def pull_image(self, image_name: str) -> None:
        """Pull an image from registry."""
        try:
            console.print_step(f"Pulling {image_name}")
            await run_in_executor(self.client.images.pull, image_name)
            console.print_success(f"Pulled {image_name}")
        except Exception as e:
            raise DockerError(
                f"Failed to pull image {image_name}: {e}",
                image_name=image_name,
                details={"docker_error": str(e)},
            ) from e

    async def list_images(self, registry: str | None = None) -> list[dict[str, Any]]:
        """List Docker images, optionally filtered by registry."""
        try:
            images = await run_in_executor(self.client.images.list)

            result = []
            for image in images:
                for tag in image.tags or ["<none>"]:
                    if registry is None or tag.startswith(f"{registry}/"):
                        result.append(
                            {
                                "id": image.id,
                                "tag": tag,
                                "created": image.attrs.get("Created"),
                                "size": image.attrs.get("Size", 0),
                            }
                        )

            return result

        except Exception as e:
            raise DockerError(
                f"Failed to list images: {e}",
                details={"docker_error": str(e)},
            ) from e

    async def cleanup_build_cache(self) -> None:
        """Clean up Docker build cache."""
        try:
            console.print_step("Cleaning build cache")
            result = await run_command_async(
                ["docker", "system", "prune", "-f", "--volumes"]
            )
            result.check()
            console.print_success("Build cache cleaned")
        except Exception as e:
            console.print_warning(f"Cache cleanup failed: {e}")

    def close(self) -> None:
        """Close Docker client connection."""
        if hasattr(self, "client"):
            self.client.close()
