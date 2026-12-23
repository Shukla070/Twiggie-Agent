"""Order status simulator.

Status is calculated from how long ago the order was placed. Nothing runs in the background,
so a server restart cannot leave an order stuck.
"""

from datetime import datetime, timedelta
from enum import StrEnum


class OrderStatus(StrEnum):
    PLACED = "PLACED"
    ACCEPTED = "ACCEPTED"
    PREPARING = "PREPARING"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


# Seconds after placing at which each status starts. Shortened so a demo takes five minutes.
TIMELINE = [
    (0, OrderStatus.PLACED),
    (20, OrderStatus.ACCEPTED),
    (120, OrderStatus.PREPARING),
    (180, OrderStatus.OUT_FOR_DELIVERY),
    (300, OrderStatus.DELIVERED),
]

# Once the kitchen starts cooking, it is too late to cancel.
CANCELLABLE = {OrderStatus.PLACED, OrderStatus.ACCEPTED}
FINISHED = {OrderStatus.DELIVERED, OrderStatus.CANCELLED}


def status_at(placed_at: datetime, now: datetime, cancelled_at: datetime | None) -> OrderStatus:
    if cancelled_at is not None:
        return OrderStatus.CANCELLED
    elapsed = (now - placed_at).total_seconds()
    current = OrderStatus.PLACED
    for starts_at, status in TIMELINE:
        if elapsed >= starts_at:
            current = status
    return current


def history(
    placed_at: datetime, now: datetime, cancelled_at: datetime | None
) -> list[tuple[OrderStatus, datetime]]:
    """Every status reached so far, with the time it started."""
    end = cancelled_at or now
    steps = [
        (status, placed_at + timedelta(seconds=starts_at))
        for starts_at, status in TIMELINE
        if starts_at == 0 or placed_at + timedelta(seconds=starts_at) <= end
    ]
    if cancelled_at is not None:
        steps.append((OrderStatus.CANCELLED, cancelled_at))
    return steps
