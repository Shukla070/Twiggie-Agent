"""Delivery time = time to cook + time to travel."""

from math import asin, ceil, cos, radians, sin, sqrt

EARTH_RADIUS_KM = 6371
ROAD_FACTOR = 1.3  # roads are longer than a straight line
RIDER_SPEED_KMPH = 25  # average speed in city traffic
MAX_DELIVERY_KM = 25  # also stops orders from another city


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Straight-line distance between two points on Earth (haversine formula)."""
    lat1, lng1, lat2, lng2 = map(radians, (lat1, lng1, lat2, lng2))
    a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * asin(sqrt(a))


def travel_minutes(km: float) -> float:
    return km * ROAD_FACTOR / RIDER_SPEED_KMPH * 60


def eta_minutes(prep_minutes: int, km: float) -> int:
    """Round up: arriving a little early is better than breaking a promise."""
    return ceil(prep_minutes + travel_minutes(km))
