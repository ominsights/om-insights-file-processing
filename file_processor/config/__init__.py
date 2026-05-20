# file_processor/config/__init__.py
"""
Configuration module for file processing service.

Provides:
- VerticalConfigLoader: Load vertical-specific settings
- get_vertical_config: Convenience function for quick access

Usage:
    from file_processor.config import get_vertical_config
    
    config = get_vertical_config("default")
    print(config.limits.max_file_size_mb)  # 100
    print(config.parsing.llamaparse_mode)  # premium
"""
from file_processor.config.vertical_loader import (VerticalConfigLoader, VerticalConfig, VerticalLimits,
												   VerticalParsing, VerticalChunking, VerticalVectors,
												   get_vertical_config, )

__all__=["VerticalConfigLoader", "VerticalConfig", "VerticalLimits", "VerticalParsing", "VerticalChunking",
		 "VerticalVectors", "get_vertical_config", ]
