"""Seed taste-dimension keys only; administrators supply mappings and product tags."""
from app.taste.models import TasteDimension


DIMENSIONS = (
    ("type", "نوع محصول"),
    ("session", "سبک مصرف"),
    ("social", "جمع یا تنهایی"),
    ("intensity", "شدت"),
    ("convenience", "سهولت"),
    ("ritual", "آیین مصرف"),
    ("flavor_family", "خانوادهٔ طعم"),
    ("flavor_notes", "یادداشت طعم"),
    ("strength", "قدرت"),
    ("budget", "بودجه"),
    ("format", "فرمت"),
)


def seed_taste_data(db) -> dict[str, int]:
    """Insert missing dimension keys without replacing administrator changes."""
    created = 0
    for sort_order, (key, label_fa) in enumerate(DIMENSIONS, start=1):
        row = db.query(TasteDimension).filter(TasteDimension.key == key).first()
        if row is None:
            db.add(TasteDimension(key=key, label_fa=label_fa, is_active=True, sort_order=sort_order * 10))
            created += 1
    db.flush()
    return {"dimensions_created": created}
