"""Insert the initial hookah fit and slot keys without inventing product data."""
import json

from app.hookah_builder.models import BuilderSlot, FitInterface


INTERFACES = (
    ("bowl_seat", "نشیمن سری", "enum", ""),
    ("base_joint", "اتصال پایه", "enum", ""),
    ("hose_port", "اتصال شلنگ", "enum", ""),
    ("hmd_seat", "نشیمن مدیریت حرارت", "enum", ""),
    ("downstem_depth", "عمق لوله داخلی", "number", "mm"),
)

SLOTS = (
    ("stem", "ساق", "hookah-stem", "product", False, ("base_joint", "bowl_seat", "downstem_depth")),
    ("base", "بدنه و پایه", "hookah-base", "product", False, ("base_joint", "hose_port")),
    ("bowl", "سری", "hookah-bowl", "product", False, ("bowl_seat", "hmd_seat")),
    ("mouthpiece", "سَری دهنی", "hookah-mouthpiece", "product", True, ()),
    ("grommet", "واشر", "hookah-grommet", "product", False, ()),
    ("hmd", "مدیریت حرارت", "hookah-hmd", "product", False, ("hmd_seat",)),
    ("hose", "شلنگ", "hookah-hose", "product", False, ("hose_port",)),
    ("charcoal", "ذغال", "charcoal", "product", False, ()),
    ("tongs", "انبر", "hookah-tongs", "product", False, ()),
    ("burner", "سرشعله", "hookah-burner", "product", False, ()),
    ("tobacco", "تنباکو", "hookah-tobacco", "flavor_suggest", True, ()),
)


def seed_hookah_builder(db) -> dict[str, int]:
    """Insert missing interface/slot definitions; preserve existing admin edits."""
    created_interfaces = 0
    created_slots = 0

    for sort_order, (key, label_fa, kind, unit) in enumerate(INTERFACES, start=1):
        row = db.query(FitInterface).filter(FitInterface.key == key).first()
        if row is None:
            db.add(FitInterface(
                key=key, label_fa=label_fa, kind=kind, unit=unit,
                is_active=True, sort_order=sort_order * 10,
            ))
            created_interfaces += 1

    db.flush()
    for sort_order, (key, label_fa, product_type_key, kind, is_optional, required) in enumerate(SLOTS, start=1):
        row = db.query(BuilderSlot).filter(BuilderSlot.key == key).first()
        if row is None:
            row = BuilderSlot(
                key=key,
                label_fa=label_fa,
                product_type_key=product_type_key,
                kind=kind,
                is_optional=is_optional,
                required_interface_keys_json=json.dumps(list(required), ensure_ascii=False),
                is_active=True,
                sort_order=sort_order * 10,
            )
            db.add(row)
            created_slots += 1
        elif row.product_type_key is None:
            # Fill only an empty mapping; never replace an administrator's value.
            row.product_type_key = product_type_key
        if key == "bowl":
            required_keys = json.loads(row.required_interface_keys_json or "[]")
            if not isinstance(required_keys, list):
                required_keys = []
            if "hmd_seat" not in required_keys:
                row.required_interface_keys_json = json.dumps([*required_keys, "hmd_seat"], ensure_ascii=False)

    db.flush()
    return {"interfaces_created": created_interfaces, "slots_created": created_slots}
