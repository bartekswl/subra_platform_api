import base64
import hashlib
import hmac
import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
from botocore.stub import Stubber
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.config import Settings
from app.db import connect, execute
from app.main import create_app
from app.products.blazeaudit.admin import provision
from app.products.blazeaudit.backups import cleanup_expired
from app.products.blazeaudit.credentials import KeyWrapper
from app.products.blazeaudit.models import Transfer
from app.products.blazeaudit.storage import BackupStorage

BASE = "/v1/blazeaudit"
PASSWORD = secrets.token_urlsafe(32)


class TestStorage:
    __test__ = False

    def __init__(self):
        self.objects = {}
        self.uploads = {}

    def upload(self, backup, seconds):
        upload = self.transfer(backup, seconds)
        self.uploads[upload.url] = backup
        return upload

    def download(self, backup, seconds):
        return self.transfer(backup, seconds)

    def transfer(self, backup, seconds):
        return Transfer(url=f'https://storage.example.test/{backup["object_key"]}',
                        expires_at=datetime.now(UTC) + timedelta(seconds=seconds), required_headers={})

    def put(self, url, content):
        backup = self.uploads[url]
        assert backup["object_key"] not in self.objects
        self.objects[backup["object_key"]] = content

    def get(self, url):
        return self.objects[urlparse(url).path.removeprefix("/")]

    def verified(self, backup):
        content = self.objects.get(backup["object_key"])
        return (content is not None and len(content) == backup["size_bytes"]
                and hashlib.sha256(content).digest() == backup["sha256"])

    def delete(self, object_key):
        self.objects.pop(object_key, None)


@pytest.fixture
def service():
    runtime_url = os.getenv("TEST_BLAZEAUDIT_DATABASE_URL")
    migration_url = os.getenv("TEST_MIGRATION_DATABASE_URL")
    if not runtime_url or not migration_url:
        pytest.skip("Provide test-role URLs for a disposable migrated PostgreSQL database.")
    settings = Settings(_env_file=None, blazeaudit_database_url=runtime_url,
                        blazeaudit_wrapping_key=secrets.token_hex(32), blazeaudit_s3_bucket="demo-test")
    admin = connect(SecretStr(migration_url))
    storage = TestStorage()
    with TestClient(create_app(settings, storage=storage)) as client:
        yield client, admin, KeyWrapper(settings), storage
    admin.dispose()


def create_account(service, limit=2):
    _, admin, wrapper, _ = service
    email = f"{uuid4().hex}@example.com"
    raw_key = secrets.token_bytes(32)
    account_id = provision(admin, wrapper, email, limit, PASSWORD, raw_key)
    return email, raw_key, account_id


def credentials(email):
    return ({"email": email, "password": PASSWORD, "installation_id": str(uuid4()), "device_name": "Demo PC"},
            {"Authorization": f"Bearer {secrets.token_urlsafe(32)}"})


def signed_request(client, account_credentials, raw_key):
    payload, headers = account_credentials
    challenge_response = client.post(f"{BASE}/sessions/challenge", json={
        "email": payload["email"], "installation_id": payload["installation_id"],
    }, headers=headers)
    assert challenge_response.status_code == 200
    challenge = challenge_response.json()["challenge"]
    proof_key = hmac.digest(raw_key, b"BlazeAudit.enrollment.proof.v1", "sha256")
    proof = hmac.digest(proof_key, challenge.encode("ascii"), "sha256").hex()
    return dict(payload, challenge=challenge, proof=proof), headers


def sign_in(client, account_credentials, raw_key):
    payload, headers = signed_request(client, account_credentials, raw_key)
    return client.post(f"{BASE}/sessions", json=payload, headers=headers)


def test_device_limit_is_atomic_and_retry_reuses_the_slot(service):
    client, admin, _, _ = service
    assert client.get(f"{BASE}/health").json() == {"status": "ok"}
    assert client.get(f"{BASE}/openapi.json").json()["servers"] == [{"url": BASE}]
    email, raw_key, account_id = create_account(service, limit=1)
    requests = [credentials(email), credentials(email)]
    assert sign_in(client, credentials(email), secrets.token_bytes(32)).status_code == 401
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda attempt: sign_in(client, attempt, raw_key), requests))
    assert sorted(result.status_code for result in results) == [200, 409]
    winner = 0 if results[0].status_code == 200 else 1
    enrollment = results[winner].json()
    assert set(enrollment["key"]) == {"id", "fingerprint"}
    assert enrollment["key"]["fingerprint"] == hashlib.sha256(raw_key).hexdigest()
    assert results[1 - winner].json()["code"] == "device_limit_reached"
    retry = sign_in(client, requests[winner], raw_key)
    assert retry.json() == enrollment
    assert retry.headers["cache-control"] == "no-store"
    response = client.get(f"{BASE}/account", headers=requests[winner][1])
    assert response.status_code == 200
    assert response.json()["account"]["active_device_count"] == 1
    assert "key_x" not in response.json()["key"]
    with admin.begin() as connection:
        execute(connection, """
            UPDATE blazeaudit.accounts SET status = 'suspended' WHERE id = :id
        """, id=account_id)
    assert client.get(f"{BASE}/account", headers=requests[winner][1]).status_code == 403


def test_enrollment_requires_fresh_proof_bound_to_the_installation(service, monkeypatch):
    client, admin, _, _ = service
    email, raw_key, _ = create_account(service)
    credentials_for_device = credentials(email)
    original, headers = credentials_for_device
    route = f"{BASE}/sessions"
    assert client.post(route, json=original, headers=headers).status_code == 422

    payload, headers = signed_request(client, credentials_for_device, raw_key)
    assert client.post(route, json=dict(payload, password="wrong"), headers=headers).status_code == 401
    assert client.post(route, json=dict(payload, installation_id=str(uuid4())), headers=headers).status_code == 401
    assert client.post(route, json=payload, headers=credentials(email)[1]).status_code == 401
    assert client.post(route, json=dict(payload, email="someone-else@example.com"), headers=headers).status_code == 401
    with monkeypatch.context() as clock:
        clock.setattr("app.products.blazeaudit.enrollment.time", lambda: datetime.now(UTC).timestamp() + 120)
        assert client.post(route, json=payload, headers=headers).status_code == 401

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: client.post(route, json=payload, headers=headers), range(2)))
    assert sorted(result.status_code for result in results) == [200, 401]
    assert client.post(route, json=payload, headers=headers).status_code == 401
    assert client.get(f"{BASE}/account", headers=headers).status_code == 200

    with admin.begin() as connection:
        execute(connection, "UPDATE blazeaudit.devices SET key_verified_at = NULL WHERE installation_id = :id",
                id=original["installation_id"])
    assert client.get(f"{BASE}/account", headers=headers).status_code == 401
    assert sign_in(client, credentials_for_device, raw_key).status_code == 200


def test_verified_encrypted_backup_can_be_downloaded_by_another_device(service):
    client, admin, _, storage = service
    email, raw_key, _ = create_account(service)
    first, second = credentials(email), credentials(email)
    first[0]["device_name"] = "Office PC"
    second[0]["device_name"] = "Field laptop"
    enrollment = sign_in(client, first, raw_key)
    second_enrollment = sign_in(client, second, raw_key)
    assert enrollment.status_code == second_enrollment.status_code == 200
    assert second_enrollment.json()["key"] == enrollment.json()["key"]
    assert second_enrollment.json()["device"]["id"] != enrollment.json()["device"]["id"]
    assert client.get(f"{BASE}/devices", headers=second[1]).status_code == 404
    foreign_email, foreign_key, _ = create_account(service)
    foreign = credentials(foreign_email)
    assert sign_in(client, foreign, foreign_key).status_code == 200

    nonce = secrets.token_bytes(12)
    plaintext = b"Synthetic inspection data"
    content = nonce + AESGCM(raw_key).encrypt(nonce, plaintext, None)
    reservation = {
        "key_id": enrollment.json()["key"]["id"], "format_version": 2, "size_bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(), "snapshot_at": datetime.now(UTC).isoformat(),
        "description": "  Before inspection  ",
    }
    url = f"{BASE}/backups/{uuid4()}"
    pending = client.put(url, headers=first[1], json=reservation)
    assert pending.status_code == 200
    assert pending.json()["status"] == "pending"
    assert client.post(f"{url}/download", headers=second[1]).status_code == 404
    assert client.post(f"{url}/complete", headers=first[1]).json()["code"] == "upload_incomplete"
    assert client.get(f"{BASE}/backups", headers=second[1]).json()["items"] == []
    assert client.put(url, headers=first[1], json=dict(reservation, size_bytes=999)).status_code == 409
    storage.put(pending.json()["upload"]["url"], content)
    ready = client.post(f"{url}/complete", headers=first[1])
    assert ready.status_code == 200
    assert ready.json()["status"] == "ready"
    assert ready.json()["description"] == "Before inspection"
    assert ready.json()["source_device_name"] == "Office PC"
    first[0]["device_name"] = "Renamed PC"
    assert sign_in(client, first, raw_key).status_code == 200
    assert client.post(f"{url}/complete", headers=second[1]).json() == ready.json()
    assert client.put(url, headers=first[1], json=reservation).json() == ready.json()
    assert client.get(f"{BASE}/backups", headers=second[1]).json()["items"] == [ready.json()]
    assert client.post(f"{url}/download", headers=foreign[1]).status_code == 404
    download = client.post(f"{url}/download", headers=second[1])
    assert download.status_code == 200
    encrypted = storage.get(download.json()["download"]["url"])
    assert hashlib.sha256(encrypted).hexdigest() == download.json()["backup"]["sha256"]
    assert AESGCM(raw_key).decrypt(encrypted[:12], encrypted[12:], None) == plaintext

    assert client.patch(url, headers=foreign[1], json={"description": "Foreign"}).status_code == 404
    annotated = client.patch(url, headers=second[1], json={"description": "Updated note"})
    assert annotated.status_code == 200
    assert annotated.json()["description"] == "Updated note"
    assert annotated.json()["source_device_name"] == "Office PC"
    assert client.get(f"{BASE}/backups", headers=first[1]).json()["items"] == [annotated.json()]
    assert client.delete(url, headers=foreign[1]).status_code == 404
    assert client.delete(url, headers=second[1]).status_code == 204
    assert client.delete(url, headers=first[1]).status_code == 204
    assert client.get(f"{BASE}/backups", headers=first[1]).json()["items"] == []
    assert client.post(f"{url}/download", headers=first[1]).status_code == 404
    assert client.put(url, headers=first[1], json=reservation).status_code == 409
    object_key = urlparse(download.json()["download"]["url"]).path.removeprefix("/")
    assert object_key in storage.objects
    with admin.begin() as connection:
        execute(connection, """
            UPDATE blazeaudit.backups SET reserved_at = now() - interval '4 hours',
                ready_at = now() - interval '3 hours', expires_at = now() - interval '2 hours'
            WHERE object_key = :key
        """, key=object_key)
    assert cleanup_expired(admin, storage) == 1
    assert object_key not in storage.objects
    assert cleanup_expired(admin, storage) == 0


def test_s3_signs_required_headers_and_compares_provider_checksum():
    settings = Settings(_env_file=None, blazeaudit_database_url="unused",
                        blazeaudit_wrapping_key=secrets.token_hex(32), blazeaudit_s3_bucket="demo-test",
                        blazeaudit_s3_access_key_id=secrets.token_hex(16),
                        blazeaudit_s3_secret_access_key=secrets.token_hex(32))
    storage = BackupStorage(settings)
    backup = {"object_key": "test/backup", "size_bytes": 4, "sha256": hashlib.sha256(b"demo").digest()}
    upload = storage.upload(backup, 60)
    query = parse_qs(urlparse(upload.url).query)
    assert query["X-Amz-SignedHeaders"] == ["content-length;host;if-none-match;x-amz-checksum-sha256"]
    assert upload.required_headers["If-None-Match"] == "*"
    assert upload.required_headers["Content-Length"] == "4"

    params = {"Bucket": "demo-test", "Key": "test/backup", "ChecksumMode": "ENABLED"}
    with Stubber(storage.client) as stub:
        stub.add_response("head_object", {"ContentLength": 4, "ChecksumSHA256": "different"}, params)
        stub.add_response("head_object", {"ContentLength": 4, "ChecksumSHA256":
                          base64.b64encode(backup["sha256"]).decode("ascii")}, params)
        assert not storage.verified(backup)
        assert storage.verified(backup)
