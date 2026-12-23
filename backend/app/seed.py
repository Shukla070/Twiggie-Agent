"""Load the restaurants and dishes dataset. Safe to run again: it updates existing rows.

Usage: python -m app.seed
"""

import json

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal
from app.models import Dish, Restaurant


def _upsert(session: Session, model: type, rows: list[dict]) -> None:
    statement = insert(model)
    changes = {name: statement.excluded[name] for name in rows[0] if name != "id"}
    session.execute(statement.on_conflict_do_update(index_elements=["id"], set_=changes), rows)


def seed(session: Session) -> tuple[int, int]:
    counts = []
    for model, filename in [(Restaurant, "restaurants.json"), (Dish, "dishes.json")]:
        rows = json.loads((settings.data_dir / filename).read_text(encoding="utf-8"))
        _upsert(session, model, rows)
        counts.append(len(rows))
    return counts[0], counts[1]


if __name__ == "__main__":
    with SessionLocal.begin() as db:
        restaurants, dishes = seed(db)
    print(f"Loaded {restaurants} restaurants and {dishes} dishes.")
