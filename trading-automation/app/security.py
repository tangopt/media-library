import hmac


def verify_secret(provided: str, expected: str) -> bool:
    """Constant-time comparison of the alert's shared secret against the
    configured one. An empty expected secret always fails closed so the
    webhook can never be misconfigured into accepting anything."""
    if not expected:
        return False
    return hmac.compare_digest(provided or "", expected)
