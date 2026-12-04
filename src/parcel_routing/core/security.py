from hashlib import sha256


def hash_shop_key(key: str) -> str:
    return sha256(key.encode()).hexdigest()
