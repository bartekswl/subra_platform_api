import base64
import hashlib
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


def sign_in(client, account_credentials):
    payload, headers = account_credentials
    return client.post(f"{BASE}/sessions", json=payload, headers=headers)


def test_device_limit_is_atomic_and_retry_reuses_the_slot(service):
    client, admin, _, _ = service
    assert client.get(f"{BASE}/health").json() == {"status": "ok"}
    assert client.get(f"{BASE}/openapi.json").json()["servers"] == [{"url": BASE}]
    email, raw_key, account_id = create_account(service, limit=1)
    requests = [credentials(email), credentials(email)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda attempt: sign_in(client, attempt), requests))
    assert sorted(result.status_code for result in results) == [200, 409]
    winner = 0 if results[0].status_code == 200 else 1
    enrollment = results[winner].json()
    assert enrollment["key"]["key_x"] == raw_key.hex()
    assert results[1 - winner].json()["code"] == "device_limit_reached"
    retry = sign_in(client, requests[winner])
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


def test_verified_encrypted_backup_can_be_downloaded_by_another_device(service):
    client, _, _, storage = service
    email, raw_key, _ = create_account(service)
    first, second = credentials(email), credentials(email)
    enrollment = sign_in(client, first)
    second_enrollment = sign_in(client, second)
    assert enrollment.status_code == second_enrollment.status_code == 200
    assert second_enrollment.json()["key"] == enrollment.json()["key"]
    assert second_enrollment.json()["device"]["id"] != enrollment.json()["device"]["id"]
    foreign_email, _, _ = create_account(service)
    foreign = credentials(foreign_email)
    assert sign_in(client, foreign).status_code == 200

    nonce = secrets.token_bytes(12)
    plaintext = b"Synthetic inspection data"
    content = nonce + AESGCM(raw_key).encrypt(nonce, plaintext, None)
    reservation = {
        "key_id": enrollment.json()["key"]["id"], "format_version": 2, "size_bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(), "snapshot_at": datetime.now(UTC).isoformat(),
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
    assert client.post(f"{url}/complete", headers=second[1]).json() == ready.json()
    assert client.put(url, headers=first[1], json=reservation).json() == ready.json()
    assert client.get(f"{BASE}/backups", headers=second[1]).json()["items"] == [ready.json()]
    assert client.post(f"{url}/download", headers=foreign[1]).status_code == 404
    download = client.post(f"{url}/download", headers=second[1])
    assert download.status_code == 200
    encrypted = storage.get(download.json()["download"]["url"])
    assert hashlib.sha256(encrypted).hexdigest() == download.json()["backup"]["sha256"]
    restore_key = bytes.fromhex(second_enrollment.json()["key"]["key_x"])
    assert AESGCM(restore_key).decrypt(encrypted[:12], encrypted[12:], None) == plaintext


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
