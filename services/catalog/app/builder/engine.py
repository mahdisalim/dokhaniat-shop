"""BuilderEngine — deterministic, attribute-matched package recommender.

No SKU lists. A product is a candidate for a (room, need) when it is live and available, the admin has not
excluded it (builder_mode), and it matches the need's rule:
  * its product_type is in need.match.types, or its «کاربرد» spec field (functions) lists the need
    (when functions is filled it is authoritative), or builder_mode == "include" and the need is in its
    builder needs override;
  * its «فضای مناسب» spec field (room_use) is empty or lists the room.
Each tier covers a set of needs and prefers some product types. When nothing is available for a slot the
package gets a consult line («برای این بخش مشاوره بگیرید») that still travels into the consult BOM.
Required infrastructure (product_requires) is added once; an unavailable requirement is swapped for an
available product of the same type, else it becomes a consult line too.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any

TIER_ORDER = ["economy", "standard", "pro"]
TIER_LABELS = {"economy": "پایه", "standard": "استاندارد", "pro": "کنترل مرکزی"}
CONSULT_LINE = "برای این بخش مشاوره بگیرید"
WIRELESS = {"Wi-Fi", "Zigbee", "Bluetooth", "Z-Wave"}


def _j(v: Any, default=None):
    if default is None:
        default = []
    if v is None:
        return default
    if isinstance(v, (list, dict)):
        return v
    try:
        out = json.loads(v)
        return out if isinstance(out, type(default)) else default
    except Exception:
        return default


def _list(v) -> list[str]:
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    s = str(v or "").strip()
    return [s] if s else []


@dataclass
class BuilderAnswers:
    budget_toman: int = 150_000_000
    budget_preset: str = "custom"
    home_type: str = "apartment"
    area_sqm: float = 100
    rooms: dict[str, int] = field(default_factory=dict)
    building_state: str = "ready"
    priorities: list[str] = field(default_factory=list)
    existing_system: str = "none"
    existing_note: str = ""

    @classmethod
    def from_dict(cls, d: dict) -> "BuilderAnswers":
        return cls(
            budget_toman=int(d.get("budget_toman") or 150_000_000),
            budget_preset=str(d.get("budget_preset") or "custom"),
            home_type=str(d.get("home_type") or "apartment"),
            area_sqm=float(d.get("area_sqm") or 100),
            rooms={str(k): int(v) for k, v in (d.get("rooms") or {}).items() if int(v or 0) > 0},
            building_state=str(d.get("building_state") or "ready"),
            priorities=list(d.get("priorities") or []),
            existing_system=str(d.get("existing_system") or "none"),
            existing_note=str(d.get("existing_note") or ""),
        )


@dataclass
class PackageItem:
    product_id: int
    sku: str
    name_fa: str
    qty: int
    unit_price_toman: int
    line_toman: int
    need: str
    room: str
    why_fa: str
    is_prereq: bool = False
    alt_skus: list[str] = field(default_factory=list)
    tier: str = "standard"
    link_fallback: bool = False
    price_on_request: bool = False
    consult: bool = False          # no available product: «برای این بخش مشاوره بگیرید»
    room_label: str = ""
    need_label: str = ""
    product_type: str = ""
    slug: str = ""
    image_path: str = ""
    replaced_from: str = ""        # the unavailable product this item stands in for


@dataclass
class Package:
    tier: str
    name_fa: str
    total_toman: int
    within_budget: bool
    items: list[PackageItem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    has_price_on_request: bool = False
    consult_count: int = 0


@dataclass
class BuilderResult:
    status: str  # ok | partial | consult | insufficient
    message_fa: str
    inferred_link: str
    packages: list[Package] = field(default_factory=list)
    missing_needs: list[str] = field(default_factory=list)
    coverage_ratio: float = 0.0
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


class BuilderEngine:
    def __init__(self, *, rooms: list[dict], needs: list[dict], room_needs: dict[str, list[str]],
                 config: dict, products: list[dict]):
        self.rooms = {r["key"]: r for r in rooms if r.get("is_active", True)}
        self.needs = {}
        for n in needs:
            if not n.get("is_active", True):
                continue
            m = _j(n.get("match_json", n.get("match")), {})
            self.needs[n["key"]] = {**n, "match": m if isinstance(m, dict) else {}}
        self.room_needs = room_needs
        self.config = config or {}
        self.products = [self._norm(p) for p in products]
        self.by_id = {p["id"]: p for p in self.products}
        self.consult_line = str(self.config.get("consult_line_fa") or CONSULT_LINE)
        self.allow_por_oos = bool(self.config.get("include_out_of_stock_price_on_request", False))

    # ---- products -------------------------------------------------------------
    @staticmethod
    def _norm(p: dict) -> dict:
        specs = _j(p.get("specs_json", p.get("specs")), {})
        out = dict(p)
        out["id"] = int(p.get("id") or 0)
        out["sku"] = str(p.get("sku") or "")
        out["name_fa"] = str(p.get("name_fa") or "")
        out["slug"] = str(p.get("slug") or "")
        out["image_path"] = str(p.get("image_path") or "")
        out["product_type"] = str(p.get("product_type") or "")
        out["specs"] = specs
        out["functions"] = _list(specs.get("functions"))
        out["room_use"] = _list(specs.get("room_use"))
        out["gangs"] = str(specs.get("gangs") or "").strip()
        out["protocols"] = set(_list(specs.get("protocol")))
        out["price_toman"] = int(p.get("price_toman") or 0)
        out["price_on_request"] = bool(p.get("price_on_request", False))
        out["available"] = int(p.get("available", p.get("stock", 0)) or 0)
        out["is_active"] = bool(p.get("is_active", True))
        out["builder_mode"] = str(p.get("builder_mode") or "auto")
        out["builder_needs"] = _j(p.get("builder_needs_json", p.get("builder_needs")), [])
        out["builder_rooms"] = _j(p.get("builder_rooms_json", p.get("builder_rooms")), [])
        out["requires"] = [(int(r[0]), str(r[1] or "")) for r in (p.get("requires") or [])]
        return out

    def is_available(self, p: dict) -> bool:
        if not p["is_active"] or p["builder_mode"] == "exclude":
            return False
        if p["available"] > 0:
            return True
        return bool(p["price_on_request"] and self.allow_por_oos)

    def matches(self, p: dict, room: str, need: str) -> bool:
        n = self.needs.get(need)
        if not n:
            return False
        types = _list(n["match"].get("types"))
        if p["functions"]:
            ok = need in p["functions"]
        else:
            ok = bool(p["product_type"]) and p["product_type"] in types
        if not ok and p["builder_mode"] == "include" and need in p["builder_needs"]:
            ok = True
        if not ok:
            return False
        rooms_ok = p["room_use"] or p["builder_rooms"]
        return not rooms_ok or room in rooms_ok

    def candidates(self, room: str, need: str) -> list[dict]:
        return [p for p in self.products if self.is_available(p) and self.matches(p, room, need)]

    # ---- scoring --------------------------------------------------------------
    def _tier(self, key: str) -> dict:
        for t in self.config.get("package_tiers") or []:
            if isinstance(t, dict) and t.get("key") == key:
                return t
        return {"key": key, "label_fa": TIER_LABELS.get(key, key)}

    def _tier_keys(self) -> list[str]:
        keys = [t.get("key") for t in (self.config.get("package_tiers") or []) if isinstance(t, dict) and t.get("key")]
        return keys or TIER_ORDER

    def _preferred_link(self, state: str) -> str:
        for s in self.config.get("building_states") or []:
            if isinstance(s, dict) and s.get("key") == state:
                return s.get("preferred_link") or "wireless"
        return {"new": "wired", "renovation": "wired"}.get(state, "wireless")

    def _score(self, p: dict, need: str, tier: dict, link: str) -> tuple:
        prefer = _list(tier.get("prefer_types"))
        types = _list(self.needs[need]["match"].get("types"))
        t_rank = prefer.index(p["product_type"]) if p["product_type"] in prefer else len(prefer) + 1
        n_rank = types.index(p["product_type"]) if p["product_type"] in types else len(types) + 1
        want_g = str((self.needs[need]["match"].get("prefer") or {}).get("gangs") or "")
        g_rank = 0 if (want_g and p["gangs"] == want_g) else 1
        wireless = bool(p["protocols"] & WIRELESS)
        l_rank = 0 if (not p["protocols"] or (link == "wireless") == wireless) else 1
        # in stock before call-for-price without stock; cheaper priced items first; id for determinism
        return (t_rank, n_rank, g_rank, l_rank, 0 if p["available"] > 0 else 1,
                p["price_toman"] if p["price_toman"] > 0 else 10**15, p["id"])

    def best(self, room: str, need: str, tier: dict, link: str, pool: list[dict] | None = None) -> dict | None:
        cands = pool if pool is not None else self.candidates(room, need)
        return min(cands, key=lambda p: self._score(p, need, tier, link)) if cands else None

    # ---- items ----------------------------------------------------------------
    def _labels(self, room: str, need: str) -> tuple[str, str]:
        return ((self.rooms.get(room) or {}).get("label_fa") or room,
                (self.needs.get(need) or {}).get("label_fa") or need)

    def _why(self, room: str, need: str) -> str:
        rl, nl = self._labels(room, need)
        tpl = str(self.needs.get(need, {}).get("match", {}).get("why_fa") or "")
        return tpl.replace("{room}", rl).replace("{need}", nl) if tpl else f"برای {nl} در {rl}"

    def _item(self, p: dict, qty: int, room: str, need: str, tier: str, *, why: str = "", prereq=False,
              replaced_from: str = "") -> PackageItem:
        rl, nl = self._labels(room, need) if not prereq else ("", "زیرساخت لازم")
        por = bool(p["price_on_request"]) or p["price_toman"] <= 0
        unit = 0 if por else p["price_toman"]  # «تماس بگیرید»: never count a placeholder price in totals
        return PackageItem(
            product_id=p["id"], sku=p["sku"], name_fa=p["name_fa"], qty=qty,
            unit_price_toman=unit, line_toman=unit * qty,
            need="prereq" if prereq else need, room="" if prereq else room,
            why_fa=why or self._why(room, need), is_prereq=prereq, tier=tier,
            price_on_request=por,
            room_label=rl, need_label=nl, product_type=p["product_type"], slug=p["slug"],
            image_path=p["image_path"], replaced_from=replaced_from,
        )

    def _consult(self, qty: int, room: str, need: str, tier: str, *, prereq=False, name: str = "") -> PackageItem:
        rl, nl = self._labels(room, need) if not prereq else ("", "زیرساخت لازم")
        return PackageItem(
            product_id=0, sku="", name_fa=name or nl, qty=qty, unit_price_toman=0, line_toman=0,
            need="prereq" if prereq else need, room="" if prereq else room, why_fa=self.consult_line,
            is_prereq=prereq, tier=tier, price_on_request=True, consult=True, room_label=rl, need_label=nl,
        )

    def _qty(self, need: str, room: str, rooms: dict[str, int]) -> int:
        rule = str(self.needs.get(need, {}).get("match", {}).get("qty") or "per_room")
        return 1 if rule == "once" else max(1, int(rooms.get(room) or 1))

    def alternative(self, p: dict) -> dict | None:
        """Best available stand-in for an unavailable product: same type (+ same gang count first)."""
        pool = [q for q in self.products if q["id"] != p["id"] and self.is_available(q)
                and q["product_type"] and q["product_type"] == p["product_type"]]
        if not pool:
            return None
        return min(pool, key=lambda q: (0 if q["gangs"] == p["gangs"] else 1,
                                        q["price_toman"] if q["price_toman"] > 0 else 10**15, q["id"]))

    def _add_prereqs(self, items: list[PackageItem], tier: str) -> list[PackageItem]:
        seen = {i.product_id for i in items if i.product_id}
        consult_seen: set[int] = set()
        out = list(items)
        for it in items:
            p = self.by_id.get(it.product_id)
            if not p:
                continue
            for rid, note in p["requires"]:
                why = (f"{note} (لازم برای {p['name_fa']}؛ تعداد نهایی در مشاوره)" if note
                       else f"زیرساخت لازم برای {p['name_fa']}؛ تعداد نهایی در مشاوره")
                req = self.by_id.get(rid)
                use, replaced = (req, "") if req and self.is_available(req) else (None, "")
                if use is None and req is not None:
                    use = self.alternative(req)
                    replaced = req["name_fa"] if use else ""
                if use is not None:
                    if use["id"] not in seen:
                        seen.add(use["id"])
                        out.append(self._item(use, 1, "", "prereq", tier, why=why, prereq=True, replaced_from=replaced))
                elif rid not in consult_seen:
                    consult_seen.add(rid)
                    out.append(self._consult(1, "", "prereq", tier, prereq=True, name=(req or {}).get("name_fa") or "زیرساخت لازم"))
        return out

    def _trim_to_budget(self, items: list[PackageItem], budget: int) -> tuple[list[PackageItem], bool]:
        priced = sum(i.line_toman for i in items)
        if priced <= budget or budget <= 0:
            return items, priced <= budget or budget <= 0
        work = list(items)
        while sum(i.line_toman for i in work) > budget:
            droppable = [i for i in work if not i.is_prereq and not i.consult and i.line_toman > 0]
            if not droppable:
                break
            victim = max(droppable, key=lambda i: i.line_toman)
            if victim.qty > 1:
                victim.qty -= 1
                victim.line_toman = victim.unit_price_toman * victim.qty
            else:
                work = [i for i in work if i is not victim]
        return work, sum(i.line_toman for i in work) <= budget

    # ---- main -----------------------------------------------------------------
    def recommend(self, answers: BuilderAnswers | dict) -> BuilderResult:
        if isinstance(answers, dict):
            answers = BuilderAnswers.from_dict(answers)
        link = self._preferred_link(answers.building_state)
        pairs: list[tuple[str, str]] = []
        for room in sorted(answers.rooms, key=lambda r: (self.rooms.get(r) or {}).get("sort_order", 0)):
            if room not in self.rooms:
                continue
            for need in self.room_needs.get(room) or []:
                if need in self.needs:
                    pairs.append((room, need))
        if not pairs:
            return BuilderResult(status="insufficient", message_fa="حداقل یک اتاق را انتخاب کنید.", inferred_link=link)

        packages: list[Package] = []
        covered_any: set[str] = set()
        all_needs = {n for _, n in pairs}
        for tkey in self._tier_keys():
            tier = self._tier(tkey)
            tier_needs = set(_list(tier.get("needs"))) or all_needs
            items: list[PackageItem] = []
            once_done: set[str] = set()
            for room, need in pairs:
                if need not in tier_needs:
                    continue
                qty = self._qty(need, room, answers.rooms)
                once = str(self.needs[need]["match"].get("qty") or "") == "once"
                if once and need in once_done:
                    continue
                pick = self.best(room, need, tier, link)
                if pick is None:
                    items.append(self._consult(qty, room, need, tkey))
                else:
                    covered_any.add(need)
                    items.append(self._item(pick, qty, room, need, tkey))
                if once:
                    once_done.add(need)
            items = self._add_prereqs(items, tkey)
            items, within = self._trim_to_budget(items, answers.budget_toman)
            if not items:
                continue
            packages.append(Package(
                tier=tkey, name_fa=str(tier.get("label_fa") or TIER_LABELS.get(tkey, tkey)),
                total_toman=sum(i.line_toman for i in items), within_budget=within, items=items,
                has_price_on_request=any(i.price_on_request for i in items),
                consult_count=sum(1 for i in items if i.consult),
            ))
        missing = sorted(all_needs - covered_any)
        cov = round(len(covered_any) / len(all_needs), 3) if all_needs else 0.0
        if not covered_any:
            status, msg = "consult", "برای نیازهای انتخابی، محصول آماده‌ای در حال حاضر موجود نیست؛ فهرست نیازها را برای مشاوره بفرستید."
        elif missing:
            status, msg = "partial", "برای بعضی بخش‌ها محصول موجود نیست؛ آن بخش‌ها در فهرست با «مشاوره» مشخص شده‌اند."
        elif packages and all(not pk.has_price_on_request for pk in packages):
            status, msg = "ok", "پیشنهاد اتاق‌به‌اتاق آماده است؛ می‌توانید بسته را مستقیم به سبد خرید اضافه کنید یا برای بررسی، مشاوره بگیرید."
        else:
            status, msg = "ok", "پیشنهاد اتاق‌به‌اتاق آماده است؛ اقلام «تماس بگیرید» پس از مشاوره در پیش‌فاکتور قیمت‌گذاری می‌شوند."
        return BuilderResult(status=status, message_fa=msg, inferred_link=link, packages=packages,
                             missing_needs=missing, coverage_ratio=cov)

    def refresh_items(self, items: list[dict], tier: str = "standard") -> list[PackageItem]:
        """Re-check a saved list: keep available items, swap unavailable ones for the best available
        alternative by the same attributes (same room/need candidates, same type, same gang count), else
        turn them into consult lines."""
        tier_d = self._tier(tier)
        link = "wireless"
        out: list[PackageItem] = []
        for raw in items:
            pid = int(raw.get("product_id") or 0)
            qty = max(1, int(raw.get("qty") or 1))
            room, need = str(raw.get("room") or ""), str(raw.get("need") or "")
            prereq = bool(raw.get("is_prereq")) or need == "prereq"
            p = self.by_id.get(pid)
            if pid == 0 and not prereq and need in self.needs and room:
                fresh = self.best(room, need, tier_d, link)  # a product may have arrived since
                out.append(self._item(fresh, qty, room, need, tier) if fresh else self._consult(qty, room, need, tier))
                continue
            if p and self.is_available(p):
                out.append(self._item(p, qty, room, need, tier, prereq=prereq,
                                      why=str(raw.get("why_fa") or "")))
                continue
            alt = None
            if p is not None:
                pool = [q for q in self.products if q["id"] != pid and self.is_available(q)]
                if need in self.needs and room:
                    same_slot = [q for q in pool if self.matches(q, room, need)]
                    same_type = [q for q in same_slot if q["product_type"] == p["product_type"]]
                    same_gang = [q for q in same_type if q["gangs"] == p["gangs"]]
                    for group in (same_gang, same_type, same_slot):
                        if group:
                            alt = self.best(room, need, tier_d, link, group)
                            break
                else:
                    alt = self.alternative(p)
            if alt is not None:
                out.append(self._item(alt, qty, room, need, tier, prereq=prereq, replaced_from=p["name_fa"]))
            else:
                out.append(self._consult(qty, room, need, tier, prereq=prereq,
                                         name=(p or {}).get("name_fa") or str(raw.get("name_fa") or "")))
        return out
