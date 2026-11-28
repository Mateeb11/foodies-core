"""foodies_core: the Foodies domain (models, repository Protocols, Supabase adapter, services)."""

from . import errors, models, scoring, status, text
from .config import CoreConfig
from .errors import Conflict, FoodiesError, InvalidInput, NotAllowed, NotFound, UpstreamError
from .facade import Foodies
from .models import *  # noqa: F403  (models are part of the public API)

SUPPORTED_SCHEMA_VERSION = 1
__version__ = "0.1.0"

__all__ = [
    "SUPPORTED_SCHEMA_VERSION", "CoreConfig", "Foodies", "FoodiesError", "NotFound", "NotAllowed",
    "InvalidInput", "Conflict", "UpstreamError", "errors", "models", "scoring", "status", "text",
]
