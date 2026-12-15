from app.auth import token_valid


def test_token_valid_requires_exact_match():
    assert token_valid("secret-token", "secret-token") is True
    assert token_valid("wrong", "secret-token") is False


def test_token_valid_rejects_empty_configured_token():
    assert token_valid("anything", "") is False
    assert token_valid("", "") is False


def test_token_valid_rejects_missing_provided_token():
    assert token_valid(None, "secret-token") is False
    assert token_valid("", "secret-token") is False
