"""
Configuration Loader Utility
Loads YAML configuration and environment variables
"""

import os
import yaml
from pathlib import Path
from typing import Any, Dict
from dotenv import load_dotenv


class ConfigLoader:
    """Load and manage application configuration"""

    def __init__(self, config_path: str = None):
        """
        Initialize configuration loader
        
        Args:
            config_path: Path to config.yaml (default: config/config.yaml)
        """
        # Load environment variables
        load_dotenv()

        # Determine project root
        self.project_root = Path(__file__).parent.parent.parent
        
        # Load config file
        if config_path is None:
            config_path = self.project_root / "config" / "config.yaml"
        else:
            config_path = Path(config_path)
            
        if not config_path.exists():
            raise FileNotFoundError(f"Configuration file not found: {config_path}")
            
        with open(config_path, 'r', encoding='utf-8') as f:
            self.config = yaml.safe_load(f)
            
        # Replace environment variables in config
        self._replace_env_vars(self.config)
        
    def _replace_env_vars(self, obj: Any) -> None:
        """
        Recursively replace ${VAR_NAME} with environment variable values
        
        Args:
            obj: Dictionary or value to process
        """
        if isinstance(obj, dict):
            for key, value in obj.items():
                if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
                    env_var = value[2:-1]
                    obj[key] = os.getenv(env_var, value)
                elif isinstance(value, (dict, list)):
                    self._replace_env_vars(value)
        elif isinstance(obj, list):
            for i, item in enumerate(obj):
                if isinstance(item, str) and item.startswith("${") and item.endswith("}"):
                    env_var = item[2:-1]
                    obj[i] = os.getenv(env_var, item)
                elif isinstance(item, (dict, list)):
                    self._replace_env_vars(item)
    
    def get(self, key_path: str, default: Any = None) -> Any:
        """
        Get configuration value by dot-separated path
        
        Args:
            key_path: Dot-separated path (e.g., 'database.duckdb.path')
            default: Default value if key not found
            
        Returns:
            Configuration value
            
        Example:
            >>> config = ConfigLoader()
            >>> config.get('database.duckdb.path')
            'data_lake/DWH/crime_dwh.duckdb'
        """
        keys = key_path.split('.')
        value = self.config
        
        for key in keys:
            if isinstance(value, dict) and key in value:
                value = value[key]
            else:
                return default
                
        return value
    
    def get_path(self, key_path: str, absolute: bool = True) -> Path:
        """
        Get path from configuration
        
        Args:
            key_path: Dot-separated path to config value
            absolute: Return absolute path (default: True)
            
        Returns:
            Path object
        """
        path_str = self.get(key_path)
        if path_str is None:
            raise ValueError(f"Path not found in config: {key_path}")
            
        path = Path(path_str)
        
        if absolute and not path.is_absolute():
            path = self.project_root / path
            
        return path
    
    def get_all(self) -> Dict[str, Any]:
        """Get entire configuration dictionary"""
        return self.config.copy()
    
    @property
    def project_name(self) -> str:
        """Get project name"""
        return self.get('project.name', 'Crime BI Platform')
    
    @property
    def project_version(self) -> str:
        """Get project version"""
        return self.get('project.version', '1.0.0')


# Global instance
_config = None


def get_config(config_path: str = None) -> ConfigLoader:
    """
    Get global configuration instance (singleton pattern)
    
    Args:
        config_path: Path to config.yaml (optional)
        
    Returns:
        ConfigLoader instance
    """
    global _config
    if _config is None:
        _config = ConfigLoader(config_path)
    return _config


# Convenience function
def load_config(config_path: str = None) -> Dict[str, Any]:
    """
    Load configuration and return as dictionary
    
    Args:
        config_path: Path to config.yaml (optional)
        
    Returns:
        Configuration dictionary
    """
    return get_config(config_path).get_all()


if __name__ == "__main__":
    # Test configuration loader
    config = get_config()
    print("Project:", config.project_name)
    print("Version:", config.project_version)
    print("DuckDB Path:", config.get_path('database.duckdb.path'))
    print("ETL Years:", config.get('etl.extract.years'))
