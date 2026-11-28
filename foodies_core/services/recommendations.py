from decimal import Decimal
from uuid import UUID

from .. import scoring
from ..models import Category, Recommendation
from ..repositories import MenuRepo, PreferenceRepo, RestaurantRepo, TasteRepo


class RecommendationService:
    def __init__(self, restaurants: RestaurantRepo, menu: MenuRepo, prefs: PreferenceRepo, taste: TasteRepo,
                 user_id: UUID | None):
        self.restaurants = restaurants
        self.menu = menu
        self.prefs = prefs
        self.taste = taste
        self.user_id = user_id

    async def recommend(
        self,
        restaurant_id: UUID,
        query: str = "",
        category: Category | None = None,
        max_price: Decimal | None = None,
        limit: int = 5,
    ) -> Recommendation:
        """Load the menu and the user's whole taste profile, then rank with the pure scoring module."""
        restaurant = await self.restaurants.get(restaurant_id)
        items = await self.menu.list_for_restaurant(restaurant_id)
        prefs = await self.prefs.list(self.user_id)
        affinities = {(a.attribute_type, a.attribute_value): a.score
                      for a in await self.taste.affinities(self.user_id)}
        rated = await self.taste.rated_items(self.user_id)
        return scoring.recommend(
            items=items,
            cuisine=restaurant.cuisine,
            constraints=scoring.constraints_from(prefs),
            affinities=affinities,
            tastes=scoring.soft_tastes(prefs),
            rated=rated,
            query=query,
            category=category,
            max_price=max_price,
            limit=limit,
            restaurant_id=restaurant_id,
        )
