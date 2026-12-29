"""Discovery only. No external validation, prices, network or LLM."""

from .panel import replay
from .search import discover

__all__ = ["discover", "replay"]
