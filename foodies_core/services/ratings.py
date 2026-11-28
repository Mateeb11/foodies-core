from uuid import UUID

from ..errors import NotAllowed
from ..models import Order, RatingIn
from ..repositories import OrderRepo, RatingRepo
from .orders import to_order


class RatingService:
    def __init__(self, repo: RatingRepo, orders: OrderRepo):
        self.repo = repo
        self.orders = orders

    async def rate(self, order_id: UUID, ratings: list[RatingIn]) -> Order:
        """Rate lines of one order (1–5 stars). The database refuses orders that are not served yet."""
        order = await self.orders.get(order_id)
        line_ids = {line.id for line in order.items}
        for r in ratings:
            if r.order_item_id not in line_ids:
                raise NotAllowed("That item is not part of this order")
        for r in ratings:
            await self.repo.rate(r.order_item_id, r.stars, r.comment)
        return to_order(await self.orders.get(order_id))
