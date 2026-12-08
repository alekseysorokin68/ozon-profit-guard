from cryptography.fernet import Fernet, InvalidToken


class ApiKeyCipher:
    """Fernet encrypt/decrypt for Ozon API keys stored in the database."""

    def __init__(self, key: str) -> None:
        self._fernet = Fernet(key.encode("ascii"))

    def encrypt(self, plaintext: str) -> str:
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")

    def decrypt(self, token: str) -> str:
        try:
            return self._fernet.decrypt(token.encode("ascii")).decode("utf-8")
        except InvalidToken as exc:
            raise ValueError("Invalid Fernet token") from exc


def generate_fernet_key() -> str:
    return Fernet.generate_key().decode("ascii")
