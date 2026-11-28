from datetime import datetime
from uuid import UUID

from ..errors import InvalidInput
from ..models import Order, OrderLineIn, OrderRow
from ..repositories import OrderRepo
from ..status import kitchen_status, seconds_since


def to_order(row: OrderRow, now: datetime | None = None) -> Order:
    """Attach the derived kitchen status to a stored order."""
    return Order(
        **row.model_dump(),
        status=kitchen_status(row.lifecycle, row.confirmed_at, now),
        seconds_since_confirmed=seconds_since(row.confirmed_at, now) if row.lifecycle == "confirmed" else None,
    )


class OrderService:
    def __init__(self, repo: OrderRepo, user_id: UUID | None):
        self.repo = repo
        self.user_id = user_id

    async def propose(self, restaurant_id: UUID, lines: list[OrderLineIn],
                      conversation_id: UUID | None = None) -> Order:
        """Create a draft order (prices snapshotted by the database). Nothing is sent to the kitchen yet."""
        if not 1 <= len(lines) <= 20:
            raise InvalidInput("An order needs between 1 and 20 lines")
        order_id = await self.repo.create_draft(restaurant_id, lines, conversation_id)
        return await self.get(order_id)

    async def confirm(self, order_id: UUID) -> Order:
        await self.repo.confirm(order_id)
        return await self.get(order_id)

    async def cancel(self, order_id: UUID) -> Order:
        await self.repo.cancel(order_id)
        return await self.get(order_id)

    async def get(self, order_id: UUID, now: datetime | None = None) -> Order:
        return to_order(await self.repo.get(order_id), now)

    async def recent(self, limit: int = 5) -> list[Order]:
        return [to_order(r) for r in await self.repo.list_for_user(self.user_id, limit)]
