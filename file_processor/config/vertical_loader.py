# file_processor/config/vertical_loader.py
"""
Vertical Configuration Loader.

Loads vertical-specific settings from verticals_config.yaml.
Used by Router (for limits) and Worker (for parsing, chunking, vectors).

Usage:
    from file_processor.config.vertical_loader import VerticalConfigLoader
    
    loader = VerticalConfigLoader()
    config = loader.get_vertical_config("default")
    limits = config.limits
    parsing = config.parsing
"""
import os
from dataclasses import dataclass, field
from typing import Dict, Any, Optional, List

import yaml

from shared_layer.logging import StructuredLogger

logger=StructuredLogger.get_logger("vertical-config-loader")


@dataclass
class VerticalLimits:
	"""Processing limits for a vertical."""
	max_file_size_mb: int=50
	storage_limit_mb: int=500
	document_limit: int=100
	max_concurrent_per_user: int=5


@dataclass
class VerticalParsing:
	"""Parsing configuration for a vertical."""
	llamaparse_mode: str="standard"  # premium | standard | fast
	result_type: str="markdown"
	supported_formats: List[str]=field(default_factory=lambda: ["pdf", "docx", "txt"])


@dataclass
class VerticalChunking:
	"""Chunking configuration for a vertical."""
	strategy: str="header_based"  # header_based | recursive
	max_chunk_tokens: int=500
	overlap_tokens: int=50


@dataclass
class VerticalVectors:
	"""Vector storage configuration for a vertical."""
	index_prefix: str="default"


@dataclass
class VerticalLambda:
	"""Lambda configuration overrides for a vertical."""
	worker_memory_mb: int=1024
	worker_timeout_seconds: int=300


@dataclass
class VerticalConfig:
	"""Complete configuration for a vertical."""
	name: str
	enabled: bool
	display_name: str
	description: str
	limits: VerticalLimits
	parsing: VerticalParsing
	chunking: VerticalChunking
	vectors: VerticalVectors
	lambda_config: VerticalLambda


class VerticalConfigLoader:
	"""
	Loads and caches vertical configurations from verticals_config.yaml.
	
	Thread-safe singleton pattern for Lambda reuse.
	"""
	
	_instance: Optional["VerticalConfigLoader"]=None
	_config: Optional[Dict[str, Any]]=None
	_verticals: Dict[str, VerticalConfig]={}
	
	def __new__(cls, config_path: Optional[str] = None):
		if cls._instance is None:
			cls._instance=super().__new__(cls)
			cls._instance._load_config(config_path)
		return cls._instance
	
	def _load_config(self, config_path: Optional[str] = None) -> None:
		"""Load verticals config from YAML file."""
		if config_path is None:
			config_path=os.path.join(os.path.dirname(__file__), "verticals_config.yaml")
		
		try:
			with open(config_path, "r") as f:
				self._config=yaml.safe_load(f)
			
			logger.info("Verticals config loaded", component="VerticalConfigLoader", path=config_path,
						verticals=list(self._config.get("verticals", {}).keys()), )
		except Exception as e:
			logger.error("Failed to load verticals config", component="VerticalConfigLoader", path=config_path,
						 error=str(e), )
			self._config={"verticals": {}, "defaults": {}}
	
	def get_vertical_config(self, vertical: str) -> VerticalConfig:
		"""
		Get configuration for a specific vertical.
		
		Falls back to defaults if:
		- Vertical not found
		- Vertical is disabled
		- Vertical field is empty
		
		Args:
			vertical: Vertical name from Business Service metadata
			
		Returns:
			VerticalConfig with all settings
		"""
		# Check cache first
		if vertical in self._verticals:
			return self._verticals[vertical]
		
		# Get vertical config or defaults
		verticals=self._config.get("verticals", {})
		defaults=self._config.get("defaults", {})
		
		vertical_data=verticals.get(vertical, {})
		
		# Use defaults if vertical not found or disabled
		if not vertical_data or not vertical_data.get("enabled", False):
			logger.debug("Using default config", component="VerticalConfigLoader", vertical=vertical,
						 reason="not_found" if not vertical_data else "disabled", )
			vertical_data=defaults
			vertical="default"
		
		# Build config object
		config=VerticalConfig(name=vertical, enabled=vertical_data.get("enabled", True),
							  display_name=vertical_data.get("display_name", vertical.title()),
							  description=vertical_data.get("description", ""),
							  limits=self._build_limits(vertical_data.get("limits", {}), defaults.get("limits", {})),
							  parsing=self._build_parsing(vertical_data.get("parsing", {}),
														  defaults.get("parsing", {})),
							  chunking=self._build_chunking(vertical_data.get("chunking", {}),
															defaults.get("chunking", {})),
							  vectors=self._build_vectors(vertical_data.get("vectors", {}),
														  defaults.get("vectors", {})),
							  lambda_config=self._build_lambda(vertical_data.get("lambda", {})), )
		
		# Cache for reuse
		self._verticals[vertical]=config
		
		return config
	
	def get_limits_for_vertical(self, vertical: str) -> VerticalLimits:
		"""Get just the limits for a vertical (convenience method for Router)."""
		return self.get_vertical_config(vertical).limits
	
	def get_enabled_verticals(self) -> List[str]:
		"""Get list of enabled vertical names."""
		verticals=self._config.get("verticals", {})
		return [name for name, data in verticals.items() if data.get("enabled", False)]
	
	def is_vertical_enabled(self, vertical: str) -> bool:
		"""Check if a vertical is enabled."""
		verticals=self._config.get("verticals", {})
		return verticals.get(vertical, {}).get("enabled", False)
	
	def get_subscription_tier_limits(self, tier: str) -> Dict[str, Any]:
		"""Get limits for a subscription tier (overrides vertical limits)."""
		tiers=self._config.get("subscription_tiers", {})
		return tiers.get(tier, {})
	
	# ─── Private builders ───────────────────────────────────────────────────
	
	def _build_limits(self, vertical_limits: Dict, default_limits: Dict) -> VerticalLimits:
		"""Build VerticalLimits with fallback to defaults."""
		return VerticalLimits(
			max_file_size_mb=vertical_limits.get("max_file_size_mb", default_limits.get("max_file_size_mb", 50)),
			storage_limit_mb=vertical_limits.get("storage_limit_mb", default_limits.get("storage_limit_mb", 500)),
			document_limit=vertical_limits.get("document_limit", default_limits.get("document_limit", 100)),
			max_concurrent_per_user=vertical_limits.get("max_concurrent_per_user",
														default_limits.get("max_concurrent_per_user", 5)), )
	
	def _build_parsing(self, vertical_parsing: Dict, default_parsing: Dict) -> VerticalParsing:
		"""Build VerticalParsing with fallback to defaults."""
		return VerticalParsing(
			llamaparse_mode=vertical_parsing.get("llamaparse_mode", default_parsing.get("llamaparse_mode", "standard")),
			result_type=vertical_parsing.get("result_type", default_parsing.get("result_type", "markdown")),
			supported_formats=vertical_parsing.get("supported_formats",
												   default_parsing.get("supported_formats", ["pdf", "docx", "txt"])), )
	
	def _build_chunking(self, vertical_chunking: Dict, default_chunking: Dict) -> VerticalChunking:
		"""Build VerticalChunking with fallback to defaults."""
		return VerticalChunking(
			strategy=vertical_chunking.get("strategy", default_chunking.get("strategy", "header_based")),
			max_chunk_tokens=vertical_chunking.get("max_chunk_tokens", default_chunking.get("max_chunk_tokens", 500)),
			overlap_tokens=vertical_chunking.get("overlap_tokens", default_chunking.get("overlap_tokens", 50)), )
	
	def _build_vectors(self, vertical_vectors: Dict, default_vectors: Dict) -> VerticalVectors:
		"""Build VerticalVectors with fallback to defaults."""
		return VerticalVectors(
			index_prefix=vertical_vectors.get("index_prefix", default_vectors.get("index_prefix", "default")), )
	
	def _build_lambda(self, vertical_lambda: Dict) -> VerticalLambda:
		"""Build VerticalLambda config."""
		return VerticalLambda(worker_memory_mb=vertical_lambda.get("worker_memory_mb", 1024),
							  worker_timeout_seconds=vertical_lambda.get("worker_timeout_seconds", 300), )


# Convenience function for quick access
def get_vertical_config(vertical: str) -> VerticalConfig:
	"""Get vertical configuration (convenience function)."""
	return VerticalConfigLoader().get_vertical_config(vertical)
