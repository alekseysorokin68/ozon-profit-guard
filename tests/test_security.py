from cryptography.fernet import Fernet
from src.core.security import ApiKeyCipher, generate_fernet_key


def test_encrypt_decrypt_roundtrip() -> None:
    key = generate_fernet_key()
    cipher = ApiKeyCipher(key)
    secret = "ozon-api-key-секрет-123"
    token = cipher.encrypt(secret)
    assert token != secret
    assert cipher.decrypt(token) == secret


def test_different_tokens_for_same_plaintext() -> None:
    key = generate_fernet_key()
    cipher = ApiKeyCipher(key)
    a = cipher.encrypt("same")
    b = cipher.encrypt("same")
    assert a != b  # Fernet uses random IV
    assert cipher.decrypt(a) == cipher.decrypt(b)


def test_decrypt_invalid_token_raises() -> None:
    cipher = ApiKeyCipher(generate_fernet_key())
    try:
        cipher.decrypt("not-a-valid-token")
    except ValueError as exc:
        assert "Invalid Fernet token" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_wrong_key_fails_decrypt() -> None:
    cipher_a = ApiKeyCipher(generate_fernet_key())
    cipher_b = ApiKeyCipher(generate_fernet_key())
    token = cipher_a.encrypt("secret")
    try:
        cipher_b.decrypt(token)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError with wrong key")


def test_generate_key_is_valid_fernet() -> None:
    key = generate_fernet_key()
    Fernet(key.encode("ascii"))
