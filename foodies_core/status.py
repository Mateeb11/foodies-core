"""Pure: derive the kitchen status of an order from its lifecycle and confirmation time.

Mirrors `internal.order_is_served` in the database (served after 30 s). Nothing is stored or scheduled.
"""

from datetime import UTC, datetime

from .models import KitchenStatus, OrderLifecycle

CONFIRMED_SECONDS = 10
SERVED_SECONDS = 30


def kitchen_status(
    lifecycle: OrderLifecycle, confirmed_at: datetime | None, now: datetime | None = None
) -> KitchenStatus:
    if lifecycle == "draft":
        return "draft"
    if lifecycle == "cancelled":
        return "cancelled"
    if confirmed_at is None:  # should not happen (DB check constraint), be safe
        return "confirmed"
    age = ((now or datetime.now(UTC)) - confirmed_at).total_seconds()
    if age < CONFIRMED_SECONDS:
        return "confirmed"
    if age < SERVED_SECONDS:
        return "preparing"
    return "served"


def seconds_since(confirmed_at: datetime | None, now: datetime | None = None) -> int | None:
    if confirmed_at is None:
        return None
    return max(0, int(((now or datetime.now(UTC)) - confirmed_at).total_seconds()))
