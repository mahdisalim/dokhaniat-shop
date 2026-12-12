from app.config import settings
from app.templates import wrap_html


def test_email_uses_configured_brand_colors_and_optional_logo(monkeypatch):
    from app import templates

    monkeypatch.setattr(settings, "shop_name_fa", "فروشگاه آزمایشی")
    monkeypatch.setattr(settings, "mail_brand_color", "#123456")
    monkeypatch.setattr(settings, "mail_bg_color", "#abcdef")
    monkeypatch.setattr(settings, "mail_text_color", "#234567")
    monkeypatch.setattr(settings, "mail_soft_bg_color", "#fedcba")
    monkeypatch.setattr(settings, "mail_logo_url", "https://cdn.marketplace.test/logo.svg")
    monkeypatch.setattr(templates, "public_url", lambda url: url)

    rendered = wrap_html('<p style="color:#a67730;background:#fbf7f2">سلام</p>', {})

    assert "فروشگاه آزمایشی" in rendered
    assert "background:#abcdef" in rendered
    assert "color:#234567" in rendered
    assert "color:#123456" in rendered
    assert "background:#fedcba" in rendered
    assert 'src="https://cdn.marketplace.test/logo.svg"' in rendered
    assert "#a67730" not in rendered
    assert "#fbf7f2" not in rendered


def test_email_omits_logo_when_not_configured(monkeypatch):
    monkeypatch.setattr(settings, "mail_logo_url", "")

    rendered = wrap_html("<p>پیام</p>", {})

    assert "<img " not in rendered
