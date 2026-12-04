"""Cercospora leaf spot and white mold risk models from the ACREE platform, as plain Python (no database)."""
from . import cercospora, scoring, white_mold

__all__ = ["cercospora", "scoring", "white_mold"]
__version__ = "0.1.0"
