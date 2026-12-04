import base64
from datetime import UTC, datetime, timedelta

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.errors import temporarily_unavailable

from .models import Transfer


class BackupStorage:
    def __init__(self, settings):
        self.bucket = settings.blazeaudit_s3_bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.blazeaudit_s3_endpoint,
            region_name=settings.blazeaudit_s3_region,
            aws_access_key_id=(settings.blazeaudit_s3_access_key_id.get_secret_value()
                               if settings.blazeaudit_s3_access_key_id else None),
            aws_secret_access_key=(settings.blazeaudit_s3_secret_access_key.get_secret_value()
                                   if settings.blazeaudit_s3_secret_access_key else None),
            config=Config(signature_version="s3v4", connect_timeout=5, read_timeout=10,
                          retries={"total_max_attempts": 2}),
        )

    def upload(self, backup, seconds):
        checksum = base64.b64encode(backup["sha256"]).decode("ascii")
        size = backup["size_bytes"]
        return self.presign(
            "put_object", backup["object_key"], seconds,
            {"ChecksumSHA256": checksum, "ContentLength": size, "IfNoneMatch": "*"},
            {"x-amz-checksum-sha256": checksum, "Content-Length": str(size), "If-None-Match": "*"},
        )

    def download(self, backup, seconds):
        return self.presign("get_object", backup["object_key"], seconds, {}, {})

    def presign(self, operation, object_key, seconds, params, headers):
        expires_at = datetime.now(UTC) + timedelta(seconds=seconds)
        try:
            url = self.client.generate_presigned_url(
                operation, Params={"Bucket": self.bucket, "Key": object_key, **params},
                ExpiresIn=seconds,
            )
        except (BotoCoreError, ClientError):
            raise temporarily_unavailable() from None
        if not url.startswith("https://"):
            raise temporarily_unavailable()
        return Transfer(url=url, expires_at=expires_at, required_headers=headers)

    def verified(self, backup):
        try:
            metadata = self.client.head_object(
                Bucket=self.bucket, Key=backup["object_key"], ChecksumMode="ENABLED",
            )
        except ClientError as error:
            if error.response.get("ResponseMetadata", {}).get("HTTPStatusCode") == 404:
                return False
            raise temporarily_unavailable() from None
        except BotoCoreError:
            raise temporarily_unavailable() from None
        checksum = base64.b64encode(backup["sha256"]).decode("ascii")
        return metadata.get("ContentLength") == backup["size_bytes"] and metadata.get("ChecksumSHA256") == checksum

    def delete(self, object_key):
        try:
            self.client.delete_object(Bucket=self.bucket, Key=object_key)
        except (BotoCoreError, ClientError):
            raise temporarily_unavailable() from None
