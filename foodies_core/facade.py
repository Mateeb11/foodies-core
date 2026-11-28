"""`Foodies`: every service, wired to one set of repositories for one caller."""

from uuid import UUID

from .config import CoreConfig
from .repositories import Repositories
from .services import (
    AdminService,
    ConversationService,
    MenuService,
    OrderService,
    PreferenceService,
    ProfileService,
    RatingService,
    RecommendationService,
    RestaurantService,
    SettingsService,
    TasteService,
)


class Foodies:
    """Build it per request: `await Foodies.for_user(cfg, jwt, user_id=...)`.

    Or from any `Repositories` bundle (in-memory fakes, another database): `Foodies(repos, user_id)`.
    """

    def __init__(self, repos: Repositories, user_id: UUID | None = None):
        r = repos
        self.repos = repos
        self.user_id = user_id
        self.restaurants = RestaurantService(r.restaurants)
        self.menu = MenuService(r.menu, r.restaurants)
        self.taste = TasteService(r.preferences, r.taste, r.orders, user_id)
        self.preferences = PreferenceService(r.preferences, user_id, taste=self.taste)
        self.recommendations = RecommendationService(r.restaurants, r.menu, r.preferences, r.taste, user_id)
        self.orders = OrderService(r.orders, user_id)
        self.ratings = RatingService(r.ratings, r.orders)
        self.conversations = ConversationService(r.conversations, user_id)
        self.settings = SettingsService(r.settings, user_id)
        self.profiles = ProfileService(r.profiles, user_id)
        self.admin = AdminService(r.profiles, r.preferences, r.taste, r.orders, r.conversations, r.summaries,
                                  user_id)

    @classmethod
    async def for_user(cls, cfg: CoreConfig, jwt: str, user_id: UUID | str | None = None) -> "Foodies":
        """All queries run as this user (RLS). Core does not verify the JWT; the caller passes verified claims."""
        from .supabase_repo import SupabaseRepositories

        repos = await SupabaseRepositories.for_user(cfg, jwt)
        return cls(repos, UUID(str(user_id)) if user_id else None)

    @classmethod
    async def for_service(cls, cfg: CoreConfig) -> "Foodies":
        """Service role (bypasses RLS). Use only `.settings.get()` and `.settings.get_key()`."""
        from .supabase_repo import SupabaseRepositories

        return cls(await SupabaseRepositories.for_service(cfg), None)
