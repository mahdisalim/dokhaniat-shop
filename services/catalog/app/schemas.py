from pydantic import BaseModel, model_validator, Field
from typing import Any
from datetime import datetime

class SubcategoryOut(BaseModel):
    id: int
    category_id: int
    slug: str
    name_fa: str
    sort_order: int
    is_active: bool
    tagline_fa: str = ""
    icon: str = ""
    image_path: str | None = None
    page_kind: str = "products"
    show_builder: bool = False
    is_default: bool = False
    model_config = {"from_attributes": True}

class CategoryOut(BaseModel):
    id: int
    slug: str
    name_fa: str
    description_fa: str
    image_path: str | None = None
    sort_order: int
    is_active: bool
    tagline_fa: str = ""
    icon: str = ""
    consult_type: str = "general"
    restricted: bool = False
    max_qty_per_order: int | None = None
    subcategories: list[SubcategoryOut] = []
    model_config = {"from_attributes": True}

class CategoryIn(BaseModel):
    slug: str
    name_fa: str
    description_fa: str = ""
    image_path: str | None = None
    sort_order: int = 0
    is_active: bool = True

class SubcategoryIn(BaseModel):
    category_id: int
    slug: str
    name_fa: str
    sort_order: int = 0
    is_active: bool = True

class ProductOut(BaseModel):
    id: int
    subcategory_id: int | None
    sku: str
    name_fa: str
    description_fa: str
    guide_fa: str = ""
    specs_json: str
    price_toman: int
    price_on_request: bool = False
    stock: int  # available = on_hand - reserved
    on_hand: int = 0
    reserved: int = 0
    is_active: bool
    image_path: str | None = None
    gallery_json: str = "[]"
    avg_rating: float = 0
    review_count: int = 0
    slug: str | None = None
    meta_title_fa: str = ""
    meta_description_fa: str = ""
    low_stock_threshold: int = 5
    weight_grams: int | None = None
    builder_enabled: bool = False
    builder_needs_json: str = "[]"
    builder_rooms_json: str = "[]"
    builder_qty_rule: str = "per_room"
    builder_prereq_skus_json: str = "[]"
    builder_supports_wired: bool = True
    builder_supports_wireless: bool = True
    builder_tier: str = "standard"
    builder_alt_skus_json: str = "[]"
    builder_why_template_fa: str = ""
    builder_priority_tags_json: str = "[]"
    product_type: str = ""
    content_json: str = "{}"
    needs_model_code: bool = False
    builder_mode: str = "auto"
    model_config = {"from_attributes": True}

    @model_validator(mode="before")
    @classmethod
    def expose_available_stock(cls, data):
        if hasattr(data, "stock"):
            on_hand = int(getattr(data, "stock") or 0)
            reserved = int(getattr(data, "reserved", 0) or 0)
            d = {}
            for key in getattr(cls, "model_fields", {}):
                if key in ("stock", "on_hand", "reserved"):
                    continue
                if hasattr(data, key):
                    d[key] = getattr(data, key)
            d["on_hand"] = on_hand
            d["reserved"] = reserved
            d["stock"] = max(0, on_hand - reserved)
            return d
        if isinstance(data, dict) and "on_hand" not in data and "stock" in data:
            on_hand = int(data.get("stock") or 0)
            reserved = int(data.get("reserved") or 0)
            data = {**data, "on_hand": on_hand, "reserved": reserved, "stock": max(0, on_hand - reserved)}
        return data

class ProductIn(BaseModel):

    subcategory_id: int | None = None
    sku: str
    name_fa: str
    description_fa: str = ""
    guide_fa: str = ""
    specs_json: str = "{}"
    price_toman: int = 0
    price_on_request: bool = False
    stock: int = 0
    is_active: bool = True
    image_path: str | None = None
    gallery_json: str = "[]"
    is_demo: bool = False
    slug: str | None = None
    meta_title_fa: str = ""
    meta_description_fa: str = ""
    low_stock_threshold: int = 5
    weight_grams: int | None = Field(default=None, ge=1, le=1_000_000)
    builder_enabled: bool = False
    builder_needs_json: str = "[]"
    builder_rooms_json: str = "[]"
    builder_qty_rule: str = "per_room"
    builder_prereq_skus_json: str = "[]"
    builder_supports_wired: bool = True
    builder_supports_wireless: bool = True
    builder_tier: str = "standard"
    builder_alt_skus_json: str = "[]"
    builder_why_template_fa: str = ""
    product_type: str = ""
    content_json: str = "{}"
    needs_model_code: bool = False
    builder_mode: str = "auto"
    builder_priority_tags_json: str = "[]"

class ProductPatch(BaseModel):
    subcategory_id: int | None = None
    sku: str | None = None
    name_fa: str | None = None
    description_fa: str | None = None
    guide_fa: str | None = None
    specs_json: str | None = None
    price_toman: int | None = None
    price_on_request: bool | None = None
    stock: int | None = None
    is_active: bool | None = None
    image_path: str | None = None
    gallery_json: str | None = None
    slug: str | None = None
    meta_title_fa: str | None = None
    meta_description_fa: str | None = None
    builder_enabled: bool | None = None
    builder_needs_json: str | None = None
    builder_rooms_json: str | None = None
    builder_qty_rule: str | None = None
    builder_prereq_skus_json: str | None = None
    builder_supports_wired: bool | None = None
    builder_supports_wireless: bool | None = None
    builder_tier: str | None = None
    builder_alt_skus_json: str | None = None
    builder_why_template_fa: str | None = None
    builder_priority_tags_json: str | None = None
    low_stock_threshold: int | None = None
    weight_grams: int | None = Field(default=None, ge=1, le=1_000_000)
    product_type: str | None = None
    content_json: str | None = None
    needs_model_code: bool | None = None
    builder_mode: str | None = None

class SitePayloadIn(BaseModel):
    payload: dict[str, Any] = Field(default_factory=dict)

class ReviewIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    body_fa: str = ""
    user_name: str = ""

class ReviewOut(BaseModel):
    id: int
    product_id: int
    user_id: int
    user_name: str
    rating: int
    body_fa: str
    status: str
    verified_buyer: bool = False
    created_at: datetime
    model_config = {"from_attributes": True}

class StockNotifyIn(BaseModel):
    email: str
    product_id: int

class SpecAttrIn(BaseModel):
    key: str
    label_fa: str
    sort_order: int = 0

class SpecAttrOut(BaseModel):
    id: int
    category_id: int
    key: str
    label_fa: str
    sort_order: int
    model_config = {"from_attributes": True}

class MegaCatOut(BaseModel):
    id: int
    slug: str
    name_fa: str
    image_path: str | None
    tagline_fa: str = ""
    icon: str = ""
    consult_type: str = "general"
    subcategories: list[SubcategoryOut]
    featured: list[dict] = []


# --- Builder ---
class BuilderAnswersIn(BaseModel):
    budget_toman: int = 150_000_000
    budget_preset: str = "custom"
    home_type: str = "apartment"
    area_sqm: float = 100
    rooms: dict[str, int] = Field(default_factory=dict)
    building_state: str = "ready"
    priorities: list[str] = Field(default_factory=list)
    existing_system: str = "none"
    existing_note: str = ""


class ProductBuilderPatch(BaseModel):
    builder_enabled: bool | None = None
    builder_needs_json: str | None = None
    builder_rooms_json: str | None = None
    builder_qty_rule: str | None = None
    builder_prereq_skus_json: str | None = None
    builder_supports_wired: bool | None = None
    builder_supports_wireless: bool | None = None
    builder_tier: str | None = None
    builder_alt_skus_json: str | None = None
    builder_why_template_fa: str | None = None
    builder_priority_tags_json: str | None = None
    slug: str | None = None
    meta_title_fa: str | None = None
    meta_description_fa: str | None = None
    low_stock_threshold: int | None = None
