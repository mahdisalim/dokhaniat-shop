"""Inventory service. Orders talk only to this layer; the backend can be swapped later."""
from __future__ import annotations

from app.inventory.backend import InventoryBackend
from app.inventory.local import LocalDbInventory

_backend: InventoryBackend | None = None


def get_backend() -> InventoryBackend:
    global _backend
    if _backend is None:
        _backend = LocalDbInventory()
    return _backend


def available(on_hand: int, reserved: int) -> int:
    return max(0, int(on_hand or 0) - int(reserved or 0))


def product_stock_view(p) -> dict:
    on_hand = int(getattr(p, "stock", 0) or 0)
    reserved = int(getattr(p, "reserved", 0) or 0)
    return {"on_hand": on_hand, "reserved": reserved, "stock": available(on_hand, reserved)}
