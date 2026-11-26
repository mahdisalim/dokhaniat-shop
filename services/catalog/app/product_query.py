"""Shared product query filters."""
from sqlalchemy import and_
from app.models import Product


def not_deleted():
    return Product.deleted_at.is_(None)


def live_product():
    return and_(Product.is_active.is_(True), Product.deleted_at.is_(None))
