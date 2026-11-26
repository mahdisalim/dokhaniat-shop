"""Blog tags: normalization, Persian slugs, related ranking, tag endpoints."""
from app.blog import normalize_tag, normalize_tags, rank_related, tag_slug


def test_normalize_tag_persian_and_spaces():
    assert normalize_tag("  مدیريت   ساختمان ") == "مدیریت ساختمان"
    assert normalize_tag("كنترل\u200c\u200cهوشمند") == "کنترل\u200cهوشمند"
    assert normalize_tag("خانه \u200c هوشمند") == "خانه هوشمند"
    assert normalize_tag("#BMS") == "BMS"
    assert normalize_tag("\u200cبرق\u200c") == "برق"


def test_dedupe_case_insensitive_and_zwnj_equivalent():
    assert normalize_tags(["BMS", "bms", " Bms ", "خانه هوشمند", "خانه\u200cهوشمند", ""]) == ["BMS", "خانه هوشمند"]
    assert normalize_tags("KNX، bms, knx") == ["KNX", "bms"]


def test_slug_keeps_persian():
    assert tag_slug("خانه هوشمند") == "خانه-هوشمند"
    assert tag_slug("خانه\u200cهوشمند") == "خانه-هوشمند"
    assert tag_slug("KNX / BUS") == "knx-bus"
    assert tag_slug("مدیريت ساختمان") == tag_slug("مدیریت  ساختمان")


def test_related_ranking_tags_then_category_then_recency():
    cur = {"id": 1, "tags": ["BMS", "KNX", "برق"], "category": "آموزش"}
    others = [
        {"id": 2, "tags": ["bms"], "category": "اخبار", "published": "2026-01-01"},
        {"id": 3, "tags": ["BMS", "knx"], "category": "اخبار", "published": "2025-01-01"},
        {"id": 4, "tags": ["bms"], "category": "آموزش", "published": "2025-06-01"},
        {"id": 5, "tags": [], "category": "آموزش", "published": "2026-05-01"},
        {"id": 6, "tags": ["bms"], "category": "اخبار", "published": "2026-03-01"},
        {"id": 1, "tags": ["BMS"], "category": "آموزش", "published": "2026-09-01"},
    ]
    assert [o["id"] for o in rank_related(cur, others, limit=6)] == [3, 4, 6, 2, 5]
