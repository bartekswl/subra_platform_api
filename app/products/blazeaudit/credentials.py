import base64
import binascii
import hashlib
import hmac
import secrets
from collections import OrderedDict, deque
from threading import Lock
from time import monotonic

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.errors import ApiError, invalid_credentials, temporarily_unavailable

passwords = PasswordHasher()
dummy_password_hash = passwords.hash(secrets.token_urlsafe(32))


def verify_password(encoded_hash, password):
    try:
        return passwords.verify(encoded_hash, password)
    except VerificationError:
        return False


def credential_digest(authorization):
    if not authorization:
        raise invalid_credentials()
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or len(token) != 43:
        raise invalid_credentials()
    try:
        raw = base64.b64decode(token + "=", altchars=b"-_", validate=True)
    except (ValueError, binascii.Error):
        raise invalid_credentials() from None
    if len(raw) != 32 or base64.urlsafe_b64encode(raw).decode().rstrip("=") != token:
        raise invalid_credentials()
    return hashlib.sha256(raw).digest()


class KeyWrapper:
    def __init__(self, settings):
        self.key_id = settings.blazeaudit_wrapping_key_id
        self.cipher = AESGCM(bytes.fromhex(settings.blazeaudit_wrapping_key.get_secret_value()))

    def wrap(self, raw_key, account_id, key_id):
        nonce = secrets.token_bytes(12)
        return nonce + self.cipher.encrypt(nonce, raw_key, account_id.bytes + key_id.bytes)

    def unwrap(self, key):
        if key["wrapping_key_id"] != self.key_id:
            raise temporarily_unavailable()
        blob = key["wrapped_key_x"]
        try:
            raw = self.cipher.decrypt(blob[:12], blob[12:], key["account_id"].bytes + key["id"].bytes)
        except (InvalidTag, ValueError):
            raise temporarily_unavailable() from None
        if len(raw) != 32 or not hmac.compare_digest(hashlib.sha256(raw).digest(), key["fingerprint"]):
            raise temporarily_unavailable()
        return raw


class SignInLimiter:
    def __init__(self, *, window=60, bucket_limit=4096):
        self.window = window
        self.bucket_limit = bucket_limit
        self.buckets = OrderedDict()
        self.lock = Lock()

    def check(self, source, account):
        now = monotonic()
        with self.lock:
            for scope, value, limit in (("source", source, 30), ("account", account, 12)):
                key = (scope, value)
                entries = self.buckets.setdefault(key, deque())
                self.buckets.move_to_end(key)
                while entries and entries[0] <= now - self.window:
                    entries.popleft()
                if len(entries) >= limit:
                    retry = max(1, int(entries[0] + self.window - now) + 1)
                    raise ApiError(429, "rate_limited", "Try signing in again shortly.",
                                   headers={"Retry-After": str(retry)})
                entries.append(now)
                if len(self.buckets) > self.bucket_limit:
                    self.buckets.popitem(last=False)
