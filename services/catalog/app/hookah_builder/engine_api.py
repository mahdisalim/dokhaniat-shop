"""Retail-only candidate, compatibility, validation, and cart planning APIs."""
from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.hookah_builder.api import pair_status
from app.hookah_builder.models import BuilderSlot, HookahBuilderSettings
from app.marketplace import _channel_stock, _sellable, effective
from app.models import Product
from app.security import require_admin


router = APIRouter(tags=["hookah-builder-engine"])
UnknownPolicy = Literal["block", "allow_with_warning"]
PlanMode = Literal["cheapest", "fewest_shipments"]


class BuildItem(BaseModel):
    slot: str = Field(min_length=1, max_length=64)
    product_id: int = Field(gt=0)
    offer_id: int | None = Field(default=None, gt=0)
    qty: int = Field(default=1, ge=1, le=100)


class CandidateRequest(BaseModel):
    slot: str = Field(min_length=1, max_length=64)
    current_build: list[BuildItem] = Field(default_factory=list, max_length=20)
    filters: dict[str, Any] = Field(default_factory=dict)
    only_compatible: bool = True
    limit: int = Field(default=30, ge=1, le=100)


class BuildRequest(BaseModel):
    items: list[BuildItem] = Field(default_factory=list, max_length=20)


class VendorPlanRequest(BuildRequest):
    mode: PlanMode = "cheapest"


class SettingsPatch(BaseModel):
    unknown_policy: UnknownPolicy | None = None
    min_slot_coverage_for_publish: int | None = Field(default=None, ge=0, le=100)


def _require_enabled() -> None:
    if not settings.feature_hookah_builder:
        raise HTTPException(status_code=404, detail="Hookah builder is disabled")


def _slot(db: Session, key: str) -> BuilderSlot:
    row = db.query(BuilderSlot).filter(
        BuilderSlot.key == key,
        BuilderSlot.is_active.is_(True),
        BuilderSlot.kind == "product",
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "hookah_slot_unavailable", "slot": key})
    return row


@router.get("/hookah-builder/slots")
def public_slots(db: Session = Depends(get_db)):
    _require_enabled()
    rows = db.query(BuilderSlot).filter(
        BuilderSlot.is_active.is_(True), BuilderSlot.kind.in_(("product", "flavor_suggest")),
    ).order_by(BuilderSlot.sort_order, BuilderSlot.id).all()
    result = []
    for row in rows:
        try:
            required_interfaces = json.loads(row.required_interface_keys_json or "[]")
        except (TypeError, json.JSONDecodeError):
            required_interfaces = []
        result.append({
            "key": row.key,
            "label_fa": row.label_fa,
            "kind": row.kind,
            "product_type_key": row.product_type_key,
            "is_optional": bool(row.is_optional),
            "sort_order": int(row.sort_order or 0),
            "required_interface_keys": required_interfaces if isinstance(required_interfaces, list) else [],
        })
    return result


@router.post("/hookah-builder/flavor-candidates")
def flavor_candidates(payload: CandidateRequest, db: Session = Depends(get_db)):
    """Return real tobacco offers for the optional flavor step, without compatibility scoring."""
    _require_enabled()
    slot = db.query(BuilderSlot).filter(
        BuilderSlot.key == payload.slot,
        BuilderSlot.is_active.is_(True),
        BuilderSlot.kind == "flavor_suggest",
    ).first()
    if slot is None:
        raise HTTPException(status_code=404, detail={"code": "hookah_flavor_slot_unavailable"})
    return {
        "slot": slot.key,
        "candidates": _candidate_products(
            db, slot, [], payload.filters, only_compatible=False, limit=payload.limit,
        ),
    }


def _settings(db: Session) -> HookahBuilderSettings:
    row = db.get(HookahBuilderSettings, 1)
    if row is None:
        return HookahBuilderSettings(id=1, unknown_policy="allow_with_warning", min_slot_coverage_for_publish=100)
    return row


def _settings_out(row: HookahBuilderSettings) -> dict[str, Any]:
    return {
        "unknown_policy": row.unknown_policy,
        "min_slot_coverage_for_publish": int(row.min_slot_coverage_for_publish),
    }


def _specs(product: Product) -> dict[str, Any]:
    try:
        value = json.loads(product.specs_json or "{}")
    except (TypeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _offer_rows(db: Session, product: Product) -> list[dict[str, Any]]:
    rows = []
    for offer in _sellable(db, product.id, "retail"):
        price = int(effective(offer, product)["price_toman"] or 0)
        available = max(0, int(_channel_stock(offer, "retail")))
        vendor = offer.vendor
        rows.append({
            "id": int(offer.id),
            "vendor_id": int(offer.vendor_id),
            "vendor_name_fa": vendor.name_fa if vendor else "",
            "price_toman": None if product.price_on_request else price,
            "available": available,
            "in_stock": available > 0,
        })
    return rows


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _matches_filters(product: Product, offers: list[dict[str, Any]], filters: dict[str, Any]) -> bool:
    specs = _specs(product)
    min_price = _number(filters.get("min_price_toman"))
    max_price = _number(filters.get("max_price_toman"))
    if min_price is not None or max_price is not None:
        prices = [row["price_toman"] for row in offers if row["price_toman"] is not None]
        if not any((min_price is None or price >= min_price) and (max_price is None or price <= max_price) for price in prices):
            return False
    if "in_stock" in filters and bool(filters["in_stock"]) != any(row["in_stock"] for row in offers):
        return False
    for key, wanted in filters.items():
        if key in {"min_price_toman", "max_price_toman", "in_stock"}:
            continue
        actual = specs.get(key)
        if actual is None:
            return False
        if isinstance(wanted, dict):
            number = _number(actual)
            lower = _number(wanted.get("min"))
            upper = _number(wanted.get("max"))
            if number is None or (lower is not None and number < lower) or (upper is not None and number > upper):
                return False
        elif isinstance(wanted, list):
            actual_values = actual if isinstance(actual, list) else [actual]
            if not any(str(value) in {str(item) for item in actual_values} for value in wanted):
                return False
        elif str(actual).strip() != str(wanted).strip():
            return False
    return True


def _compatibility(db: Session, product_id: int, selected: list[BuildItem]) -> dict[str, Any]:
    pairs = []
    statuses = []
    for item in selected:
        if item.product_id == product_id:
            continue
        result = pair_status(db, item.product_id, product_id)
        statuses.append(result["status"])
        pairs.append({"product_id": item.product_id, **result})
    priority = {"not_applicable": -1, "compatible": 0, "needs_adapter": 1, "unknown": 2, "incompatible": 3}
    status = max(statuses, key=lambda value: priority.get(value, 2)) if statuses else "compatible"
    return {"status": status, "pairs": pairs}


def _candidate_products(
    db: Session,
    slot: BuilderSlot,
    selected: list[BuildItem],
    filters: dict[str, Any] | None = None,
    *,
    only_compatible: bool = True,
    available_only: bool = False,
    exclude_product_id: int | None = None,
    limit: int = 30,
) -> list[dict[str, Any]]:
    products = db.query(Product).filter(
        Product.product_type == slot.product_type_key,
        Product.is_active.is_(True),
        Product.deleted_at.is_(None),
    ).order_by(Product.id).all()
    out = []
    for product in products:
        if product.id == exclude_product_id:
            continue
        offers = _offer_rows(db, product)
        if not _matches_filters(product, offers, filters or {}):
            continue
        if available_only and not any(row["in_stock"] for row in offers):
            continue
        compatibility = _compatibility(db, product.id, selected)
        if only_compatible and compatibility["status"] == "incompatible":
            continue
        out.append({
            "id": int(product.id),
            "name_fa": product.name_fa,
            "slug": product.slug,
            "product_type": product.product_type,
            "image_path": product.image_path,
            "specs": _specs(product),
            "offers": offers,
            "compatibility": compatibility,
        })
    out.sort(key=lambda row: (
        not any(offer["in_stock"] for offer in row["offers"]),
        min((offer["price_toman"] for offer in row["offers"] if offer["price_toman"] is not None), default=float("inf")),
        row["id"],
    ))
    return out[:limit]


def _valid_product(db: Session, item: BuildItem, slot: BuilderSlot) -> tuple[Product | None, str | None]:
    product = db.get(Product, item.product_id)
    if product is None or not product.is_active or product.deleted_at is not None:
        return None, "product_unavailable"
    if slot.product_type_key and product.product_type != slot.product_type_key:
        return None, "product_type_does_not_match_slot"
    return product, None


def _validate(db: Session, items: list[BuildItem]) -> dict[str, Any]:
    policy = _settings(db)
    active_slots = db.query(BuilderSlot).filter(
        BuilderSlot.is_active.is_(True), BuilderSlot.kind == "product",
    ).order_by(BuilderSlot.sort_order, BuilderSlot.id).all()
    required_slots = [row for row in active_slots if not row.is_optional]
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    item_results: list[dict[str, Any]] = []
    selected_by_slot: dict[str, BuildItem] = {}
    valid_products: list[tuple[BuildItem, Product, BuilderSlot]] = []
    covered_required: set[str] = set()

    for item in items:
        if item.slot in selected_by_slot:
            errors.append({"code": "duplicate_slot", "slot": item.slot})
            continue
        selected_by_slot[item.slot] = item
        slot = next((row for row in active_slots if row.key == item.slot), None)
        if slot is None:
            errors.append({"code": "hookah_slot_unavailable", "slot": item.slot})
            item_results.append({"slot": item.slot, "product_id": item.product_id, "status": "invalid_slot"})
            continue
        product, error = _valid_product(db, item, slot)
        if error:
            errors.append({"code": error, "slot": item.slot, "product_id": item.product_id})
            item_results.append({"slot": item.slot, "product_id": item.product_id, "status": error})
            continue
        offers = _sellable(db, product.id, "retail")
        offer = next((row for row in offers if row.id == item.offer_id), None) if item.offer_id is not None else (offers[0] if offers else None)
        status = "ready"
        available = 0
        price = None
        if offer is None:
            status = "retail_offer_unavailable"
            errors.append({"code": status, "slot": item.slot, "product_id": product.id})
        else:
            available = max(0, int(_channel_stock(offer, "retail")))
            price = None if product.price_on_request else int(effective(offer, product)["price_toman"] or 0)
            if price is None:
                status = "price_on_request"
                errors.append({"code": status, "slot": item.slot, "product_id": product.id})
            elif available < item.qty:
                status = "insufficient_stock"
                errors.append({"code": status, "slot": item.slot, "product_id": product.id, "requested": item.qty, "available": available})
        if status == "ready":
            valid_products.append((item, product, slot))
            if not slot.is_optional:
                covered_required.add(slot.key)
        result = {
            "slot": item.slot, "product_id": product.id, "offer_id": offer.id if offer else item.offer_id,
            "qty": item.qty, "status": status, "available": available,
            "price_toman": price, "line_total_toman": price * item.qty if price is not None else None,
        }
        if status in {"insufficient_stock", "retail_offer_unavailable", "price_on_request"}:
            selected_elsewhere = [choice for choice in items if choice.slot != item.slot]
            replacement_slot = slot
            result["substitutes"] = _candidate_products(
                db, replacement_slot, selected_elsewhere, only_compatible=True,
                available_only=True, exclude_product_id=product.id, limit=5,
            )
        item_results.append(result)

    for slot in required_slots:
        if slot.key not in selected_by_slot:
            warnings.append({"code": "required_slot_missing", "slot": slot.key})

    compatibilities = []
    for index, (item_a, product_a, _slot_a) in enumerate(valid_products):
        for item_b, product_b, _slot_b in valid_products[index + 1:]:
            result = pair_status(db, product_a.id, product_b.id)
            pair = {"slot_a": item_a.slot, "product_a_id": product_a.id, "slot_b": item_b.slot, "product_b_id": product_b.id, **result}
            compatibilities.append(pair)
            if result["status"] == "incompatible":
                warnings.append({"code": "incompatible_products", **pair})
            elif result["status"] == "unknown":
                issue = {"code": "compatibility_unknown", **pair}
                warnings.append(issue)
            elif result["status"] == "needs_adapter":
                warnings.append({"code": "adapter_required", **pair})

    coverage = 100 if not required_slots else round(100 * len(covered_required) / len(required_slots))
    minimum = int(policy.min_slot_coverage_for_publish)
    if coverage < minimum:
        errors.append({"code": "minimum_slot_coverage_not_met", "coverage_percent": coverage, "required_percent": minimum})
    return {
        "can_publish": not errors,
        "errors": errors,
        "warnings": warnings,
        "items": item_results,
        "compatibility": compatibilities,
        "slot_coverage_percent": coverage,
        "minimum_slot_coverage_for_publish": minimum,
        "unknown_policy": policy.unknown_policy,
    }


def _vendor_candidates(db: Session, items: list[BuildItem]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rows = []
    unavailable = []
    for item in items:
        slot = _slot(db, item.slot)
        product, error = _valid_product(db, item, slot)
        if error or product is None:
            unavailable.append({"slot": item.slot, "product_id": item.product_id, "code": error or "product_unavailable"})
            continue
        choices = []
        for offer in _sellable(db, product.id, "retail"):
            available = max(0, int(_channel_stock(offer, "retail")))
            price = None if product.price_on_request else int(effective(offer, product)["price_toman"] or 0)
            if price is not None and available >= item.qty:
                choices.append({
                    "offer": offer, "slot": item.slot, "product_id": product.id,
                    "product_name_fa": product.name_fa, "qty": item.qty,
                    "vendor_id": int(offer.vendor_id), "vendor_name_fa": offer.vendor.name_fa if offer.vendor else "",
                    "offer_id": int(offer.id), "price_toman": price, "available": available,
                })
        if not choices:
            unavailable.append({"slot": item.slot, "product_id": product.id, "code": "retail_offer_unavailable_or_out_of_stock"})
        else:
            rows.append({"item": item, "choices": choices})
    return rows, unavailable


def _plan_out(rows: list[dict[str, Any]], unavailable: list[dict[str, Any]], mode: PlanMode) -> dict[str, Any]:
    remaining = list(rows)
    chosen: list[dict[str, Any]] = []
    if mode == "cheapest":
        for row in remaining:
            choice = min(row["choices"], key=lambda value: (value["price_toman"], value["vendor_id"], value["offer_id"]))
            chosen.append(choice)
    else:
        while remaining:
            vendor_ids = {choice["vendor_id"] for row in remaining for choice in row["choices"]}
            candidates = []
            for vendor_id in vendor_ids:
                matches = []
                for row in remaining:
                    own = [choice for choice in row["choices"] if choice["vendor_id"] == vendor_id]
                    if own:
                        matches.append(min(own, key=lambda value: (value["price_toman"], value["offer_id"])))
                candidates.append((len(matches), sum(item["price_toman"] for item in matches), vendor_id, matches))
            # Greedy set cover: cover the most remaining lines, then prefer lower total and stable vendor id.
            _count, _total, _vendor_id, matches = min(candidates, key=lambda value: (-value[0], value[1], value[2]))
            chosen.extend(matches)
            chosen_ids = {(item["slot"], item["product_id"]) for item in matches}
            remaining = [row for row in remaining if (row["item"].slot, row["item"].product_id) not in chosen_ids]

    groups: dict[int, dict[str, Any]] = {}
    items_out = []
    for row in chosen:
        group = groups.setdefault(row["vendor_id"], {
            "vendor_id": row["vendor_id"], "vendor_name_fa": row["vendor_name_fa"],
            "items": [], "subtotal_toman": 0,
        })
        item_out = {
            "slot": row["slot"], "product_id": row["product_id"], "product_name_fa": row["product_name_fa"],
            "offer_id": row["offer_id"], "qty": row["qty"], "vendor_id": row["vendor_id"],
            "price_toman": row["price_toman"], "line_total_toman": row["price_toman"] * row["qty"],
        }
        group["items"].append(item_out)
        group["subtotal_toman"] += item_out["line_total_toman"]
        items_out.append(item_out)
    return {
        "mode": mode, "shipment_count": len(groups), "total_toman": sum(group["subtotal_toman"] for group in groups.values()),
        "vendors": sorted(groups.values(), key=lambda value: value["vendor_id"]),
        "items": items_out, "unavailable": unavailable,
        "complete": not unavailable,
    }


@router.get("/admin/hookah-builder/settings", dependencies=[Depends(require_admin)])
def admin_get_settings(db: Session = Depends(get_db)):
    return _settings_out(_settings(db))


@router.patch("/admin/hookah-builder/settings", dependencies=[Depends(require_admin)])
def admin_patch_settings(payload: SettingsPatch, db: Session = Depends(get_db)):
    row = db.get(HookahBuilderSettings, 1)
    if row is None:
        row = HookahBuilderSettings(id=1, unknown_policy="allow_with_warning", min_slot_coverage_for_publish=100)
        db.add(row)
    changes = payload.model_dump(exclude_unset=True)
    if changes.get("unknown_policy") == "block":
        changes["unknown_policy"] = "allow_with_warning"
    for key, value in changes.items():
        if value is not None:
            setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return _settings_out(row)


@router.post("/hookah-builder/candidates")
def candidates(payload: CandidateRequest, db: Session = Depends(get_db)):
    _require_enabled()
    slot = _slot(db, payload.slot)
    selected = [item for item in payload.current_build if item.slot != slot.key]
    return {
        "slot": slot.key,
        "candidates": _candidate_products(
            db, slot, selected, payload.filters, only_compatible=payload.only_compatible, limit=payload.limit,
        ),
    }


@router.post("/hookah-builder/validate")
def validate_build(payload: BuildRequest, db: Session = Depends(get_db)):
    _require_enabled()
    return _validate(db, payload.items)


@router.post("/hookah-builder/vendor-plan")
def vendor_plan(payload: VendorPlanRequest, db: Session = Depends(get_db)):
    _require_enabled()
    rows, unavailable = _vendor_candidates(db, payload.items)
    return _plan_out(rows, unavailable, payload.mode)


@router.get("/hookah-builder/compatible-with/{product_id}")
def compatible_with(product_id: int, db: Session = Depends(get_db)):
    _require_enabled()
    product = db.get(Product, product_id)
    if product is None or not product.is_active or product.deleted_at is not None:
        raise HTTPException(status_code=404, detail={"code": "product_unavailable"})
    current_slot = db.query(BuilderSlot).filter(
        BuilderSlot.product_type_key == product.product_type,
        BuilderSlot.kind == "product", BuilderSlot.is_active.is_(True),
    ).first()
    if current_slot is None:
        raise HTTPException(status_code=404, detail={"code": "hookah_slot_unavailable"})
    context = [BuildItem(slot=current_slot.key, product_id=product.id)]
    result = []
    slots = db.query(BuilderSlot).filter(
        BuilderSlot.kind == "product", BuilderSlot.is_active.is_(True), BuilderSlot.id != current_slot.id,
    ).order_by(BuilderSlot.sort_order, BuilderSlot.id).all()
    for slot in slots:
        result.append({"slot": slot.key, "candidates": _candidate_products(db, slot, context, only_compatible=True, limit=30)})
    return {"product_id": product.id, "slots": result}


@router.post("/hookah-builder/cart-check")
def cart_check(payload: BuildRequest, db: Session = Depends(get_db)):
    _require_enabled()
    result = _validate(db, payload.items)
    return {"valid": result["can_publish"], **result}
