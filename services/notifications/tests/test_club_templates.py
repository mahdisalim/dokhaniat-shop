from app.templates import default_enabled


def test_club_template_channels_start_disabled():
    for event in ("club_points_final", "club_points_expiring", "club_reward_code"):
        assert default_enabled(event, "email") is False
        assert default_enabled(event, "sms") is False
