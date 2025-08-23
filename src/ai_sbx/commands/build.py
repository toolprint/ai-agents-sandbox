"""Docker image build command."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..exceptions import DockerError
from ..models.docker import (
    DockerBuildConfig,
    DockerGroup,
    DockerTarget,
    DockerTargetType,
)
from ..services.docker import DockerService
from ..utils.console import console
from ..utils.paths import find_project_root

if TYPE_CHECKING:
    from pathlib import Path


async def build_command(
    targets: list[str],
    *,
    force: bool = False,
    verify: bool = False,
    tag: str = "latest",
    registry: str = "ai-agents-sandbox",
    parallel: int = 3,
) -> int:
    """Build Docker images using docker-bake or direct docker build."""
    console.print_header("Building Docker Images")

    try:
        # Find project root
        project_root = find_project_root()
        if not project_root:
            raise DockerError("Not in a project directory")

        console.print_info(f"Project root: {project_root}")

        # Check for docker-bake.hcl file
        bake_file = project_root / "docker-bake.hcl"

        if bake_file.exists():
            # Use docker buildx bake
            console.print_step("Using docker buildx bake")
            docker_service = DockerService()

            variables = {
                "IMAGE_TAG": tag,
                "REGISTRY": registry,
            }

            results = await docker_service.build_with_bake(
                bake_file=bake_file,
                targets=targets if targets else None,
                variables=variables,
            )
        else:
            # Use direct docker build with generated configuration
            console.print_step("Using direct docker build")
            docker_service = DockerService()

            # Generate build configuration from images directory
            config = await _generate_build_config(project_root)

            # Filter targets if specified
            if targets:
                filtered_targets = {
                    name: target
                    for name, target in config.targets.items()
                    if name in targets or any(t in name for t in targets)
                }
                config.targets = filtered_targets

            if not config.targets:
                available_targets = (
                    list(config.targets.keys()) if not targets else "none found"
                )
                console.print_error(
                    f"No matching targets found. Available: {available_targets}"
                )
                return 1

            # Build all images
            results = await docker_service.build_all_images(
                config=config,
                image_tag=tag,
                registry=registry,
                force=force,
                max_parallel=parallel,
            )

        # Verify images if requested
        if verify:
            console.print_step("Verifying built images")
            image_names = [
                f"{registry}/{name}:{tag}"
                for name in results
                if results[name].succeeded
            ]

            verification_results = await docker_service.verify_images_exist(image_names)

            for image_name, exists in verification_results.items():
                if exists:
                    console.print_success(f"✓ {image_name}")
                else:
                    console.print_error(f"✗ {image_name}")

        # Summary
        successful = sum(1 for r in results.values() if r.succeeded)
        failed = sum(1 for r in results.values() if r.failed)

        if failed > 0:
            console.print_error(
                f"Build completed with {failed} failures out of {len(results)} targets"
            )
            return 1
        else:
            console.print_success(f"All {successful} targets built successfully!")
            return 0

    except DockerError as e:
        console.print_error(f"Docker build failed: {e}")
        return 1
    except Exception as e:
        console.print_error(f"Unexpected build error: {e}")
        return 1


async def _generate_build_config(project_root: Path) -> DockerBuildConfig:
    """Generate build configuration from images directory structure."""
    images_dir = project_root / "images"

    if not images_dir.exists():
        raise DockerError(f"Images directory not found: {images_dir}")

    config = DockerBuildConfig()

    # Define image build order and dependencies based on current structure
    image_configs = [
        # Base images (no dependencies)
        {
            "name": "tinyproxy-base",
            "path": "tinyproxy-base",
            "type": DockerTargetType.BASE,
        },
        {
            "name": "devcontainer",
            "path": "devcontainer-base",
            "type": DockerTargetType.BASE,
        },
        # Service images (depend on base)
        {
            "name": "tinyproxy",
            "path": "tinyproxy",
            "type": DockerTargetType.SERVICE,
            "depends_on": ["tinyproxy-base"],
        },
        {
            "name": "tinyproxy-registry",
            "path": "tinyproxy-registry",
            "type": DockerTargetType.SERVICE,
            "depends_on": ["tinyproxy-base"],
        },
        {
            "name": "docker-dind",
            "path": "docker-dind",
            "type": DockerTargetType.SERVICE,
        },
        # Variant images (depend on devcontainer)
        {
            "name": "devcontainer-dotnet",
            "path": "devcontainer-dotnet",
            "type": DockerTargetType.VARIANT,
            "depends_on": ["devcontainer"],
        },
        {
            "name": "devcontainer-golang",
            "path": "devcontainer-golang",
            "type": DockerTargetType.VARIANT,
            "depends_on": ["devcontainer"],
        },
    ]

    # Create targets for existing image directories
    for image_config in image_configs:
        image_dir = images_dir / image_config["path"]
        dockerfile = image_dir / "Dockerfile"

        if image_dir.exists() and dockerfile.exists():
            target = DockerTarget(
                name=image_config["name"],
                context=project_root,  # Build context is project root
                dockerfile=dockerfile,
                target_type=image_config.get("type", DockerTargetType.APPLICATION),
                depends_on=image_config.get("depends_on", []),
                args={
                    "IMAGE_TAG": "${IMAGE_TAG}",
                },
            )

            config.add_target(target)

    # Define build groups
    groups = [
        DockerGroup(
            name="default",
            targets=["devcontainer", "tinyproxy", "docker-dind"],
            description="Default images for basic functionality",
        ),
        DockerGroup(
            name="all",
            targets=list(config.targets.keys()),
            description="All available images",
        ),
        DockerGroup(
            name="base",
            targets=["tinyproxy-base", "devcontainer"],
            description="Base images only",
        ),
        DockerGroup(
            name="proxy",
            targets=["tinyproxy-base", "tinyproxy", "tinyproxy-registry"],
            description="Proxy-related images",
        ),
        DockerGroup(
            name="variants",
            targets=["devcontainer-dotnet", "devcontainer-golang"],
            description="Language-specific devcontainer variants",
        ),
    ]

    for group in groups:
        # Only include groups that have existing targets
        existing_targets = [t for t in group.targets if t in config.targets]
        if existing_targets:
            group.targets = existing_targets
            config.add_group(group)

    if not config.targets:
        raise DockerError(f"No valid Docker targets found in {images_dir}")

    console.print_info(f"Found {len(config.targets)} build targets")
    return config
