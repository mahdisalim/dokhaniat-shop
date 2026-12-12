from app.branding import affiliate_cookie_name


def test_affiliate_cookie_name_is_scoped_to_the_configured_brand():
    assert affiliate_cookie_name("shop") == "shop_aff"
    assert affiliate_cookie_name("") == "mkt_aff"
    assert affiliate_cookie_name("shop", "custom_aff") == "custom_aff"
    assert affiliate_cookie_name("shop", "   ") == "shop_aff"
