"""Az üres opcionális kapcsolat- és titokértékek kezelése."""

from duna.config import EMPTY_AS_NONE_FIELDS, Settings


def test_empty_optional_urls_and_secrets_are_treated_as_not_configured():
    settings = Settings(
        admin_database_url="",
        anon_database_url="   ",
        feedback_reader_database_url="\t",
        feedback_review_database_url="",
        feedback_limiter_secret="",
        login_session_database_url="",
        login_limiter_secret="  ",
    )
    for field in (
        "admin_database_url",
        "anon_database_url",
        "feedback_reader_database_url",
        "feedback_review_database_url",
        "feedback_limiter_secret",
        "login_session_database_url",
        "login_limiter_secret",
    ):
        assert field in EMPTY_AS_NONE_FIELDS
        assert getattr(settings, field) is None


def test_the_trusted_proxy_lists_keep_their_meaningful_empty_string():
    assert "feedback_limiter_trusted_proxy_cidrs" not in EMPTY_AS_NONE_FIELDS
    assert "login_trusted_proxy_cidrs" not in EMPTY_AS_NONE_FIELDS
    settings = Settings(
        feedback_limiter_trusted_proxy_cidrs="",
        login_trusted_proxy_cidrs="",
    )
    assert settings.feedback_limiter_trusted_proxy_cidrs == ""
    assert settings.login_trusted_proxy_cidrs == ""


def test_non_empty_optional_urls_are_kept():
    settings = Settings(admin_database_url="postgresql+asyncpg://user:pw@db/duna")
    assert settings.admin_database_url == "postgresql+asyncpg://user:pw@db/duna"
