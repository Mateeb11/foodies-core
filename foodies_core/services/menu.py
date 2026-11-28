from decimal import Decimal
from uuid import UUID

from ..errors import NotFound
from ..models import Category, Constraints, MenuItem, MenuItemCard
from ..repositories import MenuRepo, RestaurantRepo
from ..scoring import hard_filter, query_matches
from ..text import tokens


class MenuService:
    def __init__(self, repo: MenuRepo, restaurants: RestaurantRepo):
        self.repo = repo
        self.restaurants = restaurants

    async def for_restaurant(self, restaurant_id: UUID) -> list[MenuItem]:
        return await self.repo.list_for_restaurant(restaurant_id)

    async def search(
        self,
        restaurant_id: UUID,
        query: str = "",
        category: Category | None = None,
        max_price: Decimal | None = None,
        vegetarian_only: bool = False,
        constraints: Constraints | None = None,
    ) -> list[MenuItem]:
        """Any query token in name/name_ar/description/ingredients/tags/dish_family. Constraints hide unsafe items."""
        items = await self.repo.list_for_restaurant(restaurant_id)
        q = tokens(query)
        items = [
            i for i in items
            if (not q or query_matches(i, q))
            and (category is None or i.category == category)
            and (max_price is None or i.price <= max_price)
            and (not vegetarian_only or i.is_vegetarian)
        ]
        if constraints is not None:
            items, _ = hard_filter(items, constraints)
        return items

    async def get(self, item_id: UUID) -> MenuItem:
        found = await self.repo.get_many([item_id])
        if not found:
            raise NotFound("Menu item not found")
        return found[0]

    async def cards(self, ids: list[UUID]) -> list[MenuItemCard]:
        """Display cards in the requested order; unknown ids are skipped."""
        by_id = {i.id: i for i in await self.repo.get_many(list(dict.fromkeys(ids)))}
        names: dict[UUID, str] = {}
        for rid in {i.restaurant_id for i in by_id.values()}:
            names[rid] = (await self.restaurants.get(rid)).name
        return [
            MenuItemCard(**by_id[i].model_dump(include=set(MenuItemCard.model_fields)),
                         restaurant_name=names[by_id[i].restaurant_id])
            for i in dict.fromkeys(ids) if i in by_id
        ]
