import base64
import hashlib
import hmac
import secrets
from datetime import UTC, datetime
from time import time

from app.db import execute
from app.errors import invalid_credentials

CHALLENGE_LIFETIME = 120


class EnrollmentChallenges:
    def __init__(self, settings):
        wrapping_key = bytes.fromhex(settings.blazeaudit_wrapping_key.get_secret_value())
        self.signing_key = hmac.digest(wrapping_key, b"BlazeAudit.enrollment.challenge.v1", "sha256")

    def _signature(self, payload, digest, body):
        identity = payload.email.lower().encode("utf-8") + b"\0" + payload.installation_id.bytes
        return hmac.digest(self.signing_key, identity + digest + body, "sha256")

    def issue(self, payload, digest):
        expires = int(time()) + CHALLENGE_LIFETIME
        body = expires.to_bytes(8, "big") + secrets.token_bytes(32)
        return base64.urlsafe_b64encode(body + self._signature(payload, digest, body)).decode("ascii")

    def validate(self, payload, digest):
        token = base64.urlsafe_b64decode(payload.challenge)
        body, signature = token[:40], token[40:]
        expires = int.from_bytes(body[:8], "big")
        now = int(time())
        if not now < expires <= now + CHALLENGE_LIFETIME or not hmac.compare_digest(
            signature, self._signature(payload, digest, body)
        ):
            raise invalid_credentials()
        return datetime.fromtimestamp(expires, UTC)


def verify_key_proof(payload, raw_key):
    proof_key = hmac.digest(raw_key, b"BlazeAudit.enrollment.proof.v1", "sha256")
    proof = hmac.digest(proof_key, payload.challenge.encode("ascii"), "sha256")
    if not hmac.compare_digest(proof, bytes.fromhex(payload.proof)):
        raise invalid_credentials()


def consume_challenge(connection, challenge, expires_at):
    execute(connection, "DELETE FROM blazeaudit.used_enrollment_challenges WHERE expires_at <= now()")
    used = execute(connection, """
        INSERT INTO blazeaudit.used_enrollment_challenges (digest, expires_at)
        SELECT :digest, :expires_at WHERE :expires_at > clock_timestamp()
        ON CONFLICT DO NOTHING RETURNING digest
    """, digest=hashlib.sha256(challenge.encode("ascii")).digest(), expires_at=expires_at)
    if used.scalar_one_or_none() is None:
        raise invalid_credentials()
