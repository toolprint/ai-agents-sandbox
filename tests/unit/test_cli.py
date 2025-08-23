"""Test the main CLI functionality."""

import pytest
from unittest.mock import patch, Mock

from ai_sbx.cli import main, setup_logging


def test_setup_logging_creates_log_dir():
    """Test that setup_logging creates the log directory."""
    with patch('ai_sbx.cli.get_ai_sbx_data_dir') as mock_get_data_dir:
        mock_log_dir = Mock()
        mock_get_data_dir.return_value = Mock()
        mock_get_data_dir.return_value.__truediv__ = Mock(return_value=mock_log_dir)
        
        setup_logging(verbose=False)
        
        mock_log_dir.mkdir.assert_called_once_with(parents=True, exist_ok=True)


def test_main_handles_keyboard_interrupt():
    """Test that main handles KeyboardInterrupt gracefully."""
    with patch('ai_sbx.cli.app') as mock_app:
        mock_app.side_effect = KeyboardInterrupt()
        
        result = main()
        
        assert result == 130


def test_main_handles_generic_exception():
    """Test that main handles generic exceptions."""
    with patch('ai_sbx.cli.app') as mock_app:
        mock_app.side_effect = ValueError("Test error")
        
        result = main()
        
        assert result == 1


def test_version_command(capsys):
    """Test version command output."""
    from ai_sbx.cli import version
    
    version()
    
    captured = capsys.readouterr()
    assert "ai-sbx version" in captured.out