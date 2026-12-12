from app.site_content import normalize_contact, normalize_site_payload


def test_scalar_migrates_into_lists():
    out, changed = normalize_contact({
        "phone": "۰۲۱-۱۲۳",
        "email": "a@example.com",
        "address": "تهران",
        "hours": "۹ تا ۱۸",
    })
    assert changed
    assert out["phones"] == [{"value": "۰۲۱-۱۲۳"}]
    assert out["emails"] == [{"value": "a@example.com"}]
    assert out["addresses"] == [{"value": "تهران"}]
    assert out["phone"] == "۰۲۱-۱۲۳"
    assert out["email"] == "a@example.com"
    assert out["address"] == "تهران"
    assert out["hours"] == "۹ تا ۱۸"
    again, changed2 = normalize_contact(out)
    assert not changed2
    assert again == out


def test_existing_lists_are_source_of_truth():
    out, _ = normalize_contact({
        "phone": "old",
        "phones": [
            {"value": "021-1", "label": "دفتر تهران"},
            {"value": "051-2", "label": "دفتر مشهد"},
        ],
        "email": "old@example.com",
        "emails": [{"value": "info@example.com"}],
        "addresses": [{"value": "خیابان ۱", "label": "تهران"}],
    })
    assert out["phone"] == "021-1"
    assert out["email"] == "info@example.com"
    assert out["address"] == "خیابان ۱"
    assert out["phones"][1]["label"] == "دفتر مشهد"
    # the leftover scalar is not appended
    assert [e["value"] for e in out["phones"]] == ["021-1", "051-2"]


def test_site_payload_hook_migrates_contact():
    payload, changed = normalize_site_payload({"site": {"name": "فروشگاه نمونه", "contact": {"phone": "123"}}})
    assert changed
    assert payload["site"]["contact"]["phones"] == [{"value": "123"}]
    assert payload["site"]["contact"]["phone"] == "123"


def test_empty_list_clears_scalar():
    out, changed = normalize_contact({
        "phone": "۰۲۱-۱۲۳",
        "phones": [],
        "email": "a@example.com",
        "emails": [{"value": ""}],
        "address": "تهران",
        "addresses": [{"value": "  "}],
    })
    assert changed
    assert out["phones"] == []
    assert out["emails"] == []
    assert out["addresses"] == []
    assert out["phone"] == ""
    assert out["email"] == ""
    assert out["address"] == ""
    again, changed2 = normalize_contact(out)
    assert not changed2
