"""Pure unit tests for fulfillment transitions (no HTTP)."""
from fastapi import HTTPException
from app.lifecycle import assert_transition, normalize, actions, next_statuses, can_cancel, label


def test_normalize_legacy():
    assert normalize("pending_payment") == "pending"
    assert normalize("paid") == "pending"
    assert normalize("processing") == "preparing"
    assert normalize("completed") == "delivered"
    assert normalize("refunded") == "cancelled"
    assert normalize("failed") == "cancelled"
    assert normalize("pending") == "pending"


def test_no_skip():
    try:
        assert_transition("pending", "shipped")
        assert False, "should 409"
    except HTTPException as e:
        assert e.status_code == 409
        assert e.detail["code"] == "invalid_transition"


def test_reason_and_tracking_required():
    try:
        assert_transition("pending", "rejected", reason="")
        assert False
    except HTTPException as e:
        assert e.status_code == 400
    try:
        assert_transition("packing", "shipped", tracking="")
        assert False
    except HTTPException as e:
        assert e.status_code == 400
    assert assert_transition("pending", "accepted") == "accepted"
    assert assert_transition("packing", "shipped", tracking="TRK") == "shipped"


def test_actions_and_cancel_window():
    labels = {a["to"]: a for a in actions("pending")}
    assert set(labels) == {"accepted", "rejected", "cancelled"}
    assert labels["rejected"]["needs_reason"]
    assert labels["accepted"]["needs_reason"] is False
    assert can_cancel("packing") and not can_cancel("shipped")
    assert not next_statuses("delivered")
    assert "پذیرش" in label("accepted") or label("accepted") == "پذیرفته‌شده"
    assert label("accepted") == "پذیرفته‌شده"
