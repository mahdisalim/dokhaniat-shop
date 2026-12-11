"""Real mobile OTP, profile decisions and creator-to-catalog article publication on disposable databases."""

import argparse
import secrets
import subprocess
from pathlib import Path

import phase2c_journey as api
from phase2c_stack import development_stack


def creator_fixture(stack):
    api.origins, env, _, _ = stack
    api.jwt_secret = env["JWT_SECRET"]
    admin = api.bearer(101, "super_admin")
    phone = "09121230001"
    password = secrets.token_hex(18)
    pending = api.call(
        "auth", "/creator/register/request", "POST", {"identifier": phone}
    )
    assert "access_token" not in pending
    proof = api.call(
        "auth",
        "/creator/register/verify",
        "POST",
        {"identifier": phone, "code": pending["dev_code"]},
    )
    assert set(proof) == {"ticket"}
    api.call(
        "auth",
        "/register/verified/complete",
        "POST",
        {"ticket": proof["ticket"], "password": password, "accept_terms": True},
        status=400,
    )
    identity = api.call(
        "auth",
        "/creator/register/complete",
        "POST",
        {"ticket": proof["ticket"], "password": password, "accept_terms": True},
    )
    api.call(
        "auth",
        "/creator/register/complete",
        "POST",
        {"ticket": proof["ticket"], "password": password, "accept_terms": True},
        status=400,
    )
    assert identity["role"] == "content_creator"
    headers = {"Authorization": "Bearer " + identity["access_token"]}
    api.call("creator", "/me/profile", "PUT", {}, headers)
    api.expect_code(
        "creator", "/me/submit", "creator_email_unverified", "POST", {}, headers, 403
    )
    email = "portfolio@example.com"
    email_code = api.call(
        "auth", "/account/identifiers/request", "POST", {"email": email}, headers
    )
    api.expect_code(
        "creator", "/me/submit", "creator_email_unverified", "POST", {}, headers, 403
    )
    linked = api.call(
        "auth",
        "/account/identifiers/verify",
        "POST",
        {"email": email, "code": email_code["dev_code"]},
        headers,
    )
    assert (
        linked["id"] == identity["user_id"]
        and linked["email_verified"]
        and linked["phone_verified"]
    )
    # Nothing in the optional portfolio is required to send a verified account for review.
    minimal = api.call("creator", "/me/submit", "POST", {}, headers)
    api.call(
        "creator",
        f"/admin/creators/{minimal['id']}/request-changes",
        "POST",
        {"reason": "ویرایش نمونهٔ آزمایشی"},
        admin,
    )
    form = {
        "slug": "qa-author",
        "display_name": "نویسنده آزمایشی",
        "bio": "معرفی",
        "content_kinds": ["article", "video"],
        "links": ["https://example.test/portfolio"],
        "topics": [],
        "consent": True,
    }
    profile = api.call("creator", "/me/profile", "PUT", form, headers)
    profile_path = "/admin/creators/" + str(profile["id"]) + "/"
    draft = {
        "title": "مقاله آزمون",
        "excerpt": "چکیده",
        "blocks_json": [{"type": "paragraph", "html": "متن"}],
    }
    api.call("creator", "/articles", "POST", draft, headers, 403)
    for action in ("request-changes", "reject", "approve"):
        api.call("creator", "/me/submit", "POST", headers=headers)
        api.call(
            "creator", profile_path + action, "POST", {"reason": "نتیجه بررسی"}, admin
        )
        assert (
            api.call("creator", "/me/notifications", headers=headers)[0]["action"]
            == action
        )
        if action != "approve":
            api.call("creator", "/me/profile", "PUT", form, headers)
    product = api.call(
        "catalog",
        "/admin/products",
        "POST",
        {
            "sku": "CREATOR-QA",
            "name_fa": "کالای آزمایشی",
            "stock": 4,
            "price_toman": 1000,
        },
        admin,
    )
    assert any(
        p["id"] == product["id"]
        for p in api.call("creator", "/products/search?q=CREATOR-QA", headers=headers)
    )
    return headers, admin, product["id"], profile_path


def journey(stack, fail=False):
    creator, admin, product, profile = creator_fixture(stack)
    draft = {
        "title": "مقاله آزمون",
        "excerpt": "چکیده",
        "blocks_json": [{"type": "product", "product_id": product}],
    }
    row = api.call("creator", "/articles", "POST", draft, creator)
    if fail:
        raise RuntimeError("injected fixture failure")
    path = "/articles/" + str(row["id"])
    review = "/admin/moderation/article/" + str(row["id"]) + "/"
    public = lambda: api.call("catalog", "/creators/qa-author")["articles"]
    for action in ("reject", "approve"):
        api.call("creator", path + "/submit", "POST", headers=creator)
        assert not public()
        api.call("creator", review + action, "POST", {"reason": "بررسی مقاله"}, admin)
        if action == "reject":
            api.call("creator", path, "PUT", draft, creator)
    assert public()[0]["title"] == draft["title"]
    assert api.call("catalog", f"/products/{product}")["articles"]
    api.call("creator", profile + "suspend", "POST", {"reason": "تعلیق آزمایشی"}, admin)
    api.call("catalog", "/creators/qa-author", status=404)
    assert not api.call("catalog", f"/products/{product}")["articles"]
    api.call("creator", profile + "reactivate", "POST", {}, admin)
    assert public()
    api.call("creator", review + "unpublish", "POST", {"reason": "لغو انتشار"}, admin)
    assert not public()


if __name__ == "__main__":
    opts = argparse.ArgumentParser()
    opts.add_argument("--exercise-failure", action="store_true")
    args = opts.parse_args()
    try:
        with development_stack(creators=True) as stack:
            container = stack[2][-1]
            directory = Path(stack[1]["MEDIA_LOCAL_DIR"]).parent
            journey(stack, args.exercise_failure)
    except RuntimeError as exc:
        if not args.exercise_failure or str(exc) != "injected fixture failure":
            raise
    assert not directory.exists()
    assert not subprocess.check_output(
        ["docker", "ps", "-aq", "--filter", f"name=^{container}$"], text=True
    ).strip()
    print(
        "PASS creator registration and article smoke"
        if not args.exercise_failure
        else "PASS injected failure cleanup"
    )
