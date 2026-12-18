"""Authentication (#37): password hashing, login check and signed session token.

Pure functions on the standard library (hashlib.scrypt, hmac). Single account: Bruno's.
Hash format: ``scrypt$n$r$p$salt$hash`` (salt and hash in URL-safe base64, no padding).
Token format: ``payload.signature`` where payload = base64(``user|expires``) and signature = HMAC-SHA256.
"""

import base64
import binascii
import hashlib
import hmac
import secrets

SESSION_SECONDS = 12 * 3600

SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_MAX_N = 2**20  # A stored hash asking for more would only burn memory and CPU.
SALT_BYTES = 16
KEY_BYTES = 32
HASH_SCHEME = "scrypt"


def _encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode(text: str) -> bytes:
    """Strict URL-safe base64 decoding; raises ValueError on any foreign character."""
    try:
        return base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True)
    except (binascii.Error, ValueError) as error:
        raise ValueError("invalid base64") from error


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=KEY_BYTES,
                          maxmem=256 * n * r)


def hash_password(password: str) -> str:
    """Salted scrypt hash of ``password``, safe to store in an environment variable."""
    if not password:
        raise ValueError("empty password")
    salt = secrets.token_bytes(SALT_BYTES)
    key = _scrypt(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
    return f"{HASH_SCHEME}${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_encode(salt)}${_encode(key)}"


def verify_password(password: str, stored: str) -> bool:
    """True if ``password`` matches ``stored``; any malformed hash is a refusal, never an error."""
    if not password or not stored:
        return False
    parts = stored.split("$")
    if len(parts) != 6 or parts[0] != HASH_SCHEME:
        return False
    try:
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt, expected = _decode(parts[4]), _decode(parts[5])
    except ValueError:
        return False
    if not (1 < n <= SCRYPT_MAX_N and n & (n - 1) == 0 and 0 < r <= 32 and 0 < p <= 16) or not salt or not expected:
        return False
    try:
        key = _scrypt(password, salt, n, r, p)
    except (ValueError, MemoryError):
        return False
    return hmac.compare_digest(key, expected)


def check_login(user: str, password: str, *, expected_user: str | None, stored_hash: str | None) -> bool:
    """True only for the configured user with the right password; no configured account means no login."""
    if not expected_user or not stored_hash or not user:
        return False
    user_ok = hmac.compare_digest(user.encode("utf-8"), expected_user.encode("utf-8"))
    password_ok = verify_password(password, stored_hash)
    return user_ok and password_ok


def _sign(payload: str, secret: str) -> str:
    return _encode(hmac.new(secret.encode("utf-8"), payload.encode("ascii"), hashlib.sha256).digest())


def make_session_token(user: str, secret: str, *, now: int) -> str:
    """Signed token naming ``user``, valid for SESSION_SECONDS from ``now`` (Unix seconds)."""
    if not user:
        raise ValueError("empty user")
    if not secret:
        raise ValueError("empty session secret")
    payload = _encode(f"{user}|{now + SESSION_SECONDS}".encode("utf-8"))
    return f"{payload}.{_sign(payload, secret)}"


def read_session_token(token: str | None, secret: str, *, now: int) -> str | None:
    """The user named by a valid, unexpired token signed with ``secret``; None otherwise."""
    if not token or not secret:
        return None
    parts = token.split(".")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        return None
    payload, signature = parts
    try:
        payload.encode("ascii")
    except UnicodeEncodeError:
        return None
    if not hmac.compare_digest(signature.encode("utf-8"), _sign(payload, secret).encode("ascii")):
        return None
    try:
        user, expires = _decode(payload).decode("utf-8").rsplit("|", 1)
        expires_at = int(expires)
    except (ValueError, UnicodeDecodeError):
        return None
    if not user or now >= expires_at:
        return None
    return user
