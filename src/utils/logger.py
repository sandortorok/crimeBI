"""
Logging Utility using Loguru
Enhanced logging with colors, rotation, and structured output
"""

import sys
from pathlib import Path
from loguru import logger
from typing import Optional

from .config_loader import get_config


class Logger:
    """Enhanced logging utility wrapper around Loguru"""

    def __init__(self):
        """Initialize logger with configuration"""
        self.config = get_config()
        self._configured = False
        
    def configure(self, log_level: str = None, log_file: str = None):
        """
        Configure logger with settings from config
        
        Args:
            log_level: Override log level (default: from config)
            log_file: Override log file path (default: from config)
        """
        if self._configured:
            return
            
        # Remove default handler
        logger.remove()
        
        # Get configuration
        level = log_level or self.config.get('logging.level', 'INFO')
        format_str = self.config.get('logging.format', 
            "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
            "<level>{message}</level>"
        )
        
        # Console handler
        if self.config.get('logging.handlers.console.enabled', True):
            colorize = self.config.get('logging.handlers.console.colorize', True)
            logger.add(
                sys.stderr,
                format=format_str,
                level=level,
                colorize=colorize,
                backtrace=True,
                diagnose=True
            )
        
        # File handler
        if self.config.get('logging.handlers.file.enabled', True):
            file_path = log_file or self.config.get('logging.handlers.file.path', 'logs/crime_bi.log')
            rotation = self.config.get('logging.handlers.file.rotation', '10 MB')
            retention = self.config.get('logging.handlers.file.retention', '30 days')
            compression = self.config.get('logging.handlers.file.compression', 'zip')
            
            # Ensure log directory exists
            log_path = Path(file_path)
            log_path.parent.mkdir(parents=True, exist_ok=True)
            
            logger.add(
                file_path,
                format=format_str,
                level=level,
                rotation=rotation,
                retention=retention,
                compression=compression,
                backtrace=True,
                diagnose=True,
                enqueue=True  # Thread-safe
            )
        
        self._configured = True
        logger.info(f"Logger configured - Level: {level}")
    
    def get_logger(self, name: str = None):
        """
        Get logger instance
        
        Args:
            name: Logger name (default: None)
            
        Returns:
            Loguru logger instance
        """
        if not self._configured:
            self.configure()
            
        if name:
            return logger.bind(name=name)
        return logger


# Global logger instance
_logger_wrapper = None


def get_logger(name: str = None):
    """
    Get global logger instance
    
    Args:
        name: Logger name for context
        
    Returns:
        Loguru logger
        
    Example:
        >>> log = get_logger('etl')
        >>> log.info("Starting ETL process")
    """
    global _logger_wrapper
    if _logger_wrapper is None:
        _logger_wrapper = Logger()
        _logger_wrapper.configure()
    
    return _logger_wrapper.get_logger(name)


# Convenience functions
def log_etl_start(job_name: str, **kwargs):
    """Log ETL job start with parameters"""
    log = get_logger('etl')
    log.info(f"🚀 ETL Job Started: {job_name}")
    for key, value in kwargs.items():
        log.debug(f"  {key}: {value}")


def log_etl_end(job_name: str, duration: float = None, status: str = "SUCCESS"):
    """Log ETL job completion"""
    log = get_logger('etl')
    emoji = "✅" if status == "SUCCESS" else "❌"
    msg = f"{emoji} ETL Job Finished: {job_name} - Status: {status}"
    if duration:
        msg += f" - Duration: {duration:.2f}s"
    log.info(msg)


def log_progress(message: str, current: int, total: int):
    """Log progress with percentage"""
    log = get_logger()
    percentage = (current / total * 100) if total > 0 else 0
    log.info(f"⏳ {message} - Progress: {current}/{total} ({percentage:.1f}%)")


if __name__ == "__main__":
    # Test logger
    log = get_logger('test')
    log.debug("This is a debug message")
    log.info("This is an info message")
    log.warning("This is a warning message")
    log.error("This is an error message")
    
    log_etl_start("test_job", years=[2020, 2021], states=['AL', 'AK'])
    log_progress("Processing files", 50, 100)
    log_etl_end("test_job", duration=12.34)
