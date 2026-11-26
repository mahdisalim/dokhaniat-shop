"""BuilderEngine — attribute matching, availability, fallback and consult lines (pure unit; no DB)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.builder.engine import BuilderEngine  # noqa: E402

ROOMS = [
    {"key": "living", "label_fa": "پذیرایی", "sort_order": 0},
    {"key": "bedroom", "label_fa": "اتاق خواب", "sort_order": 1},
    {"key": "bathroom", "label_fa": "سرویس", "sort_order": 2},
]
NEEDS = [
    {"key": "lighting", "label_fa": "روشنایی", "match_json": json.dumps({"types": ["relay-key", "command-key"], "qty": "per_room", "prefer": {"gangs": "2"}})},
    {"key": "climate", "label_fa": "کنترل دما", "match_json": json.dumps({"types": ["thermostat"], "qty": "per_room"})},
    {"key": "control", "label_fa": "کنترل مرکزی", "match_json": json.dumps({"types": ["indoor-panel"], "qty": "once"})},
    {"key": "bathroom", "label_fa": "سرویس", "match_json": json.dumps({"types": ["bathroom-switch"], "qty": "per_room"})},
]
ROOM_NEEDS = {"living": ["lighting", "climate", "control"], "bedroom": ["lighting", "climate"], "bathroom": ["bathroom"]}
CONFIG = {"package_tiers": [
    {"key": "economy", "label_fa": "پایه", "needs": ["lighting", "bathroom"], "prefer_types": ["relay-key"]},
    {"key": "standard", "label_fa": "استاندارد", "needs": ["lighting", "bathroom", "climate"], "prefer_types": ["relay-key", "thermostat"]},
    {"key": "pro", "label_fa": "کنترل مرکزی", "needs": [], "prefer_types": ["command-key", "indoor-panel"]},
]}


def P(pid, ptype, *, stock=5, gangs="", price=0, por=True, functions=None, room_use=None, mode="auto", requires=None, active=True):
    specs = {}
    if gangs:
        specs["gangs"] = gangs
    if functions is not None:
        specs["functions"] = functions
    if room_use is not None:
        specs["room_use"] = room_use
    return {"id": pid, "sku": f"S{pid}", "name_fa": f"محصول {pid}", "product_type": ptype, "specs_json": json.dumps(specs),
            "price_toman": price, "price_on_request": por, "available": stock, "is_active": active,
            "builder_mode": mode, "requires": requires or []}


def eng(products, config=None):
    return BuilderEngine(rooms=ROOMS, needs=NEEDS, room_needs=ROOM_NEEDS, config=config or CONFIG, products=products)


def pkg(res, tier):
    return next(p for p in res.packages if p["tier"] == tier) if isinstance(res, dict) else next(p for p in res.packages if p.tier == tier)


def items(res, tier):
    return pkg(res, tier).items


ANS = {"rooms": {"living": 1, "bedroom": 2, "bathroom": 1}, "budget_toman": 0}


# ---- the four required behaviours -------------------------------------------------

def test_new_product_auto_appears_without_tags():
    base = [P(1, "relay-key", gangs="2")]
    r1 = eng(base).recommend(ANS)
    assert not any(i.product_id == 99 for i in items(r1, "standard"))
    # a thermostat simply added in admin (type only, no builder tags) shows up for climate
    r2 = eng(base + [P(99, "thermostat")]).recommend(ANS)
    climate = [i for i in items(r2, "standard") if i.need == "climate"]
    assert climate and all(i.product_id == 99 and not i.consult for i in climate)
    assert {i.room for i in climate} == {"living", "bedroom"}
    assert next(i for i in climate if i.room == "bedroom").qty == 2


def test_out_of_stock_inactive_and_excluded_are_never_offered():
    prods = [P(1, "relay-key", stock=0), P(2, "relay-key", active=False), P(3, "relay-key", mode="exclude"), P(4, "command-key", stock=3)]
    r = eng(prods).recommend(ANS)
    picked = {i.product_id for p in r.packages for i in p.items if not i.consult}
    assert picked == {4}
    # call-for-price without stock is excluded unless admin allows it
    r2 = eng([P(1, "relay-key", stock=0, por=True)], {**CONFIG, "include_out_of_stock_price_on_request": True}).recommend(ANS)
    assert any(i.product_id == 1 for i in items(r2, "economy"))


def test_unavailable_choice_falls_back_to_closest_alternative():
    prods = [P(1, "relay-key", gangs="2"), P(2, "relay-key", gangs="3"), P(3, "relay-key", gangs="2"), P(4, "command-key", gangs="2")]
    e = eng(prods)
    saved = [{"product_id": 1, "qty": 2, "room": "bedroom", "need": "lighting"}]
    assert e.refresh_items(saved)[0].product_id == 1
    prods[0]["available"] = 0  # the chosen key sells out
    out = eng(prods).refresh_items(saved)[0]
    assert out.product_id == 3 and out.replaced_from == "محصول 1" and out.qty == 2  # same type + same gang count
    # live recommendation also skips it and keeps the gang preference
    light = [i for i in items(eng(prods).recommend(ANS), "economy") if i.need == "lighting"]
    assert {i.product_id for i in light} == {3}


def test_nothing_available_gives_consult_line_kept_in_bom():
    r = eng([P(1, "relay-key", stock=0)]).recommend(ANS)
    assert r.status == "consult"
    eco = items(r, "economy")
    assert eco and all(i.consult and i.product_id == 0 for i in eco)
    assert all(i.why_fa == "برای این بخش مشاوره بگیرید" for i in eco)
    bath = next(i for i in eco if i.need == "bathroom")
    assert bath.room_label == "سرویس" and bath.need_label == "سرویس" and bath.qty == 1
    # refresh of a sold-out item with no stand-in -> consult line, name kept for the BOM
    out = eng([P(1, "relay-key", stock=0)]).refresh_items([{"product_id": 1, "qty": 1, "room": "living", "need": "lighting"}])[0]
    assert out.consult and out.name_fa == "محصول 1"


# ---- matching details ------------------------------------------------------------

def test_functions_field_is_authoritative_and_room_use_limits():
    prods = [
        P(1, "relay-key", functions=["bathroom"]),                       # a key tagged only for bathrooms
        P(2, "command-key", room_use=["living"]),                        # only for the living room
        P(3, "thermostat", functions=["climate"], room_use=["bedroom"]),
    ]
    r = eng(prods).recommend(ANS)
    pro = items(r, "pro")
    light = {i.room: i for i in pro if i.need == "lighting"}
    assert light["living"].product_id == 2 and light["bedroom"].consult
    assert next(i for i in pro if i.need == "bathroom").product_id == 1
    clim = {i.room: i for i in pro if i.need == "climate"}
    assert clim["bedroom"].product_id == 3 and clim["living"].consult


def test_include_mode_override():
    p = P(7, "", mode="include")
    p["builder_needs_json"] = json.dumps(["control"])
    r = eng([p]).recommend(ANS)
    ctrl = [i for i in items(r, "pro") if i.need == "control"]
    assert len(ctrl) == 1 and ctrl[0].product_id == 7 and ctrl[0].qty == 1


def test_tiers_cover_needs_and_prefer_types():
    prods = [P(1, "relay-key", gangs="2"), P(2, "command-key", gangs="2"), P(3, "thermostat"), P(4, "indoor-panel")]
    r = eng(prods).recommend(ANS)
    eco_needs = {i.need for i in items(r, "economy")}
    assert eco_needs == {"lighting", "bathroom"}
    assert {i.product_id for i in items(r, "economy") if i.need == "lighting"} == {1}
    assert {i.product_id for i in items(r, "pro") if i.need == "lighting"} == {2}
    assert sum(1 for i in items(r, "pro") if i.need == "control") == 1


def test_requires_added_once_swapped_or_consult():
    relay, relay2 = P(50, "relay-module"), P(51, "relay-module")
    keys = [P(2, "command-key", requires=[(50, "رله لازم است")])]
    r = eng(keys + [relay, relay2]).recommend(ANS)
    pre = [i for i in items(r, "pro") if i.is_prereq]
    assert [i.product_id for i in pre] == [50] and "رله لازم است" in pre[0].why_fa
    relay["available"] = 0
    pre = [i for i in items(eng(keys + [relay, relay2]).recommend(ANS), "pro") if i.is_prereq]
    assert pre[0].product_id == 51 and pre[0].replaced_from == "محصول 50"
    pre = [i for i in items(eng(keys + [relay]).recommend(ANS), "pro") if i.is_prereq]
    assert pre[0].consult and pre[0].name_fa == "محصول 50"


def test_budget_trim_only_touches_priced_items_and_is_deterministic():
    prods = [P(1, "relay-key", price=10_000_000, por=False), P(3, "thermostat", price=40_000_000, por=False)]
    a = {"rooms": {"living": 1, "bedroom": 1}, "budget_toman": 25_000_000}
    r1, r2 = eng(prods).recommend(a), eng(prods).recommend(a)
    std = pkg(r1, "standard")
    assert std.total_toman <= 25_000_000 and std.within_budget
    assert [(i.product_id, i.qty) for i in std.items] == [(i.product_id, i.qty) for i in pkg(r2, "standard").items]


def test_no_rooms():
    assert eng([]).recommend({"rooms": {}}).status == "insufficient"


def test_priced_totals_and_call_for_price_never_counted():
    priced = [P(1, "relay-key", gangs="2", price=2_000_000, por=False), P(2, "thermostat", price=5_000_000, por=False),
              P(3, "bathroom-switch", price=1_500_000, por=False)]
    a = {"rooms": {"living": 1, "bedroom": 1, "bathroom": 1}, "budget_toman": 0}
    std = pkg(eng(priced).recommend(a), "standard")
    assert not std.has_price_on_request and std.consult_count == 0
    assert std.total_toman == sum(i.unit_price_toman * i.qty for i in std.items) == 2 * 2_000_000 + 2 * 5_000_000 + 1_500_000
    # mixed: thermostat is «تماس بگیرید» even though a stale price is stored → excluded from the total
    mixed = priced[:1] + [P(2, "thermostat", price=9_999_999, por=True)] + priced[2:]
    m = pkg(eng(mixed).recommend(a), "standard")
    assert m.has_price_on_request
    assert m.total_toman == 2 * 2_000_000 + 1_500_000
    assert all(i.unit_price_toman == 0 and i.line_toman == 0 for i in m.items if i.price_on_request)
