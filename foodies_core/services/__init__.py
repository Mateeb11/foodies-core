"""Domain services. Each depends only on repository Protocols (see `repositories.py`)."""

from .admin import AdminService
from .conversations import ConversationService
from .menu import MenuService
from .orders import OrderService
from .preferences import PreferenceService, TasteService
from .profiles import ProfileService
from .ratings import RatingService
from .recommendations import RecommendationService
from .restaurants import RestaurantService
from .settings import SettingsService

__all__ = [
    "AdminService", "ConversationService", "MenuService", "OrderService", "PreferenceService",
    "ProfileService", "RatingService", "RecommendationService", "RestaurantService", "SettingsService",
    "TasteService",
]
