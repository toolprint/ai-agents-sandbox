"""Configuration management service."""

from __future__ import annotations

import logging
import tomllib
from pathlib import Path
from typing import Any

import tomli_w

from ..exceptions import ConfigurationError
from ..models.config import GlobalConfig, ProjectConfig
from ..utils.paths import get_ai_sbx_config_dir, get_project_config_path, find_project_root


logger = logging.getLogger(__name__)


class ConfigService:
    """Service for managing global and project-specific configuration."""

    def __init__(self) -> None:
        """Initialize the configuration service."""
        self._global_config_path = get_ai_sbx_config_dir() / "config.toml"
        self._global_config: GlobalConfig | None = None

    def get_global_config(self) -> GlobalConfig:
        """Load and return global configuration."""
        if self._global_config is None:
            self._global_config = self._load_global_config()
        return self._global_config

    def save_global_config(self, config: GlobalConfig) -> None:
        """Save global configuration to disk."""
        try:
            # Ensure config directory exists
            self._global_config_path.parent.mkdir(parents=True, exist_ok=True)
            
            # Convert to dict for serialization
            config_data = self._serialize_config(config)
            
            # Write to file
            with self._global_config_path.open("wb") as f:
                tomli_w.dump(config_data, f)
                
            # Update cached config
            self._global_config = config
            
            logger.info(f"Saved global configuration to {self._global_config_path}")
            
        except Exception as e:
            raise ConfigurationError(
                f"Failed to save global configuration: {e}",
                details={"config_path": str(self._global_config_path)}
            ) from e

    def get_project_config(self, project_root: Path | None = None) -> ProjectConfig | None:
        """Load project-specific configuration if it exists."""
        if project_root is None:
            project_root = find_project_root()
        
        if project_root is None:
            return None
            
        config_path = get_project_config_path(project_root)
        if config_path is None:
            return None
            
        try:
            with config_path.open("rb") as f:
                config_data = tomllib.load(f)
                
            # Convert paths to Path objects
            config_data = self._deserialize_config_data(config_data)
            
            return ProjectConfig(**config_data)
            
        except Exception as e:
            logger.warning(f"Failed to load project configuration from {config_path}: {e}")
            return None

    def get_merged_config(self, project_root: Path | None = None) -> tuple[GlobalConfig, ProjectConfig | None]:
        """Get global config and project config (if exists) for merged usage."""
        global_config = self.get_global_config()
        project_config = self.get_project_config(project_root)
        
        return global_config, project_config

    def get_effective_worktree_settings(self, project_root: Path | None = None) -> dict[str, Any]:
        """Get effective worktree settings by merging global and project configs."""
        global_config, project_config = self.get_merged_config(project_root)
        
        # Start with global settings
        settings = {
            "worktrees_base_dir": global_config.worktrees_base_dir,
            "worktree_branch_prefix": global_config.worktree_branch_prefix,
            "worktree_dir_pattern": global_config.worktree_dir_pattern,
        }
        
        # Override with project settings if they exist
        if project_config:
            if project_config.worktrees_base_dir is not None:
                settings["worktrees_base_dir"] = project_config.worktrees_base_dir
            if project_config.worktree_branch_prefix is not None:
                settings["worktree_branch_prefix"] = project_config.worktree_branch_prefix
            if project_config.worktree_dir_pattern is not None:
                settings["worktree_dir_pattern"] = project_config.worktree_dir_pattern
        
        return settings

    def set_global_setting(self, key: str, value: Any) -> None:
        """Set a global configuration setting."""
        config = self.get_global_config()
        
        # Create a new config with the updated value
        config_dict = config.model_dump()
        
        # Handle nested keys like "notification.enabled"
        keys = key.split(".")
        current = config_dict
        
        for k in keys[:-1]:
            if k not in current:
                current[k] = {}
            current = current[k]
        
        # Convert Path strings to Path objects if needed
        if keys[-1] in ["worktrees_base_dir"] and isinstance(value, str):
            value = Path(value)
            
        current[keys[-1]] = value
        
        # Create new config instance and save
        new_config = GlobalConfig(**config_dict)
        self.save_global_config(new_config)

    def get_global_setting(self, key: str) -> Any:
        """Get a global configuration setting."""
        config = self.get_global_config()
        config_dict = config.model_dump()
        
        # Handle nested keys like "notification.enabled"
        keys = key.split(".")
        current = config_dict
        
        for k in keys:
            if k not in current:
                return None
            current = current[k]
        
        return current

    def _load_global_config(self) -> GlobalConfig:
        """Load global configuration from file or create default."""
        if not self._global_config_path.exists():
            logger.info("No global configuration found, creating default")
            config = GlobalConfig()
            self.save_global_config(config)
            return config
        
        try:
            with self._global_config_path.open("rb") as f:
                config_data = tomllib.load(f)
                
            # Convert paths to Path objects
            config_data = self._deserialize_config_data(config_data)
            
            return GlobalConfig(**config_data)
            
        except Exception as e:
            logger.warning(f"Failed to load global configuration, using defaults: {e}")
            return GlobalConfig()

    def _serialize_config(self, config: GlobalConfig | ProjectConfig) -> dict[str, Any]:
        """Serialize config to dict for TOML writing, converting Path objects to strings."""
        config_dict = config.model_dump()
        
        # Convert Path objects to strings and handle None values
        def convert_paths(obj: Any) -> Any:
            if obj is None:
                return None
            elif isinstance(obj, Path):
                return str(obj)
            elif isinstance(obj, dict):
                # Filter out None values for TOML compatibility
                return {k: convert_paths(v) for k, v in obj.items() if v is not None}
            elif isinstance(obj, list):
                return [convert_paths(item) for item in obj]
            return obj
        
        return convert_paths(config_dict)

    def _deserialize_config_data(self, config_data: dict[str, Any]) -> dict[str, Any]:
        """Deserialize config data, converting path strings to Path objects."""
        # Convert specific string keys to Path objects
        path_keys = [
            "project_dir",
            "worktree_template_path", 
            "parent_repo_path",
            "worktrees_base_dir"
        ]
        
        def convert_paths(obj: Any, key: str = "") -> Any:
            if isinstance(obj, dict):
                result = {}
                for k, v in obj.items():
                    if k in path_keys and isinstance(v, str):
                        result[k] = Path(v)
                    else:
                        result[k] = convert_paths(v, k)
                return result
            elif isinstance(obj, list):
                return [convert_paths(item) for item in obj]
            elif key in path_keys and isinstance(obj, str):
                return Path(obj)
            return obj
        
        return convert_paths(config_data)

    def reset_global_config(self) -> None:
        """Reset global configuration to defaults."""
        config = GlobalConfig()
        self.save_global_config(config)
        logger.info("Global configuration reset to defaults")

    def backup_global_config(self) -> Path:
        """Create a backup of the current global configuration."""
        if not self._global_config_path.exists():
            raise ConfigurationError("No global configuration file to backup")
        
        from datetime import datetime
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = self._global_config_path.with_suffix(f".{timestamp}.backup")
        
        import shutil
        shutil.copy2(self._global_config_path, backup_path)
        
        logger.info(f"Configuration backed up to {backup_path}")
        return backup_path

    def list_config_files(self) -> dict[str, Path | None]:
        """List all configuration files (global and project)."""
        files = {
            "global": self._global_config_path if self._global_config_path.exists() else None,
            "project": get_project_config_path(),
        }
        
        return files