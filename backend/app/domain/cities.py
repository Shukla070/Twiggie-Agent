"""The six cities Twiggy serves, with a central point used when we have no exact address."""

CITY_CENTRES: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}

ALIASES = {"bangalore": "Bengaluru", "bombay": "Mumbai", "new delhi": "Delhi", "madras": "Chennai"}


def parse_city(text: str) -> str:
    name = text.strip().lower()
    if name in ALIASES:
        return ALIASES[name]
    for city in CITY_CENTRES:
        if city.lower() == name:
            return city
    raise ValueError(f"Twiggy does not deliver in '{text}'. Cities: {', '.join(CITY_CENTRES)}.")
