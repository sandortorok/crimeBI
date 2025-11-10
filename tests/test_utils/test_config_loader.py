"""
Unit tests for config_loader module
"""

import pytest
from pathlib import Path
from src.utils.config_loader import get_config, ConfigLoader


class TestConfigLoader:
    """Test ConfigLoader class"""

    def test_get_config_singleton(self):
        """Test that get_config returns singleton instance"""
        config1 = get_config()
        config2 = get_config()
        assert config1 is config2

    def test_config_has_required_sections(self):
        """Test that config has all required sections"""
        config = get_config()

        required_sections = [
            'project',
            'paths',
            'database',
            'etl',
            'ml',
            'logging'
        ]

        for section in required_sections:
            assert config.get(section) is not None, f"Missing config section: {section}"

    def test_config_get_nested_value(self):
        """Test getting nested config values"""
        config = get_config()

        # Test nested access
        project_name = config.get('project.name')
        assert project_name is not None
        assert isinstance(project_name, str)

    def test_config_get_with_default(self):
        """Test config get with default value"""
        config = get_config()

        # Non-existent key should return default
        value = config.get('nonexistent.key', default='default_value')
        assert value == 'default_value'

    def test_config_get_path(self):
        """Test getting path values"""
        config = get_config()

        # Get a path
        dwh_path = config.get_path('paths.dwh.base')
        assert isinstance(dwh_path, str)
        assert len(dwh_path) > 0
