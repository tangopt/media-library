from app.security import verify_secret


def test_verify_secret_matches():
    assert verify_secret("abc123", "abc123") is True


def test_verify_secret_mismatch():
    assert verify_secret("wrong", "abc123") is False


def test_verify_secret_empty_expected_always_fails():
    assert verify_secret("anything", "") is False


def test_verify_secret_missing_provided():
    assert verify_secret(None, "abc123") is False
