from backend.security.passwords import (
    hash_password,
    verify_password,
)
from backend.security.tokens import (
    generate_token,
    hash_token,
    verify_token,
)


def test_password_hashing():
    password = "Strong-test-password-2026"

    encoded = hash_password(password)

    assert encoded.startswith("$argon2id$")
    assert encoded != password
    assert verify_password(password, encoded)


def test_wrong_password():
    encoded = hash_password("Correct-password-2026")

    assert not verify_password("wrong-password", encoded)


def test_password_hashes_are_salted():
    password = "Same-password-2026"

    assert hash_password(password) != hash_password(password)


def test_session_token_uniqueness():
    tokens = {generate_token() for _ in range(100)}

    assert len(tokens) == 100


def test_token_hashing():
    token = generate_token()
    encoded = hash_token(token)

    assert token != encoded
    assert len(encoded) == 64
    assert verify_token(token, encoded)
    assert not verify_token("invalid", encoded)
