"""Artifact storage abstraction (DIP) for uploading captured screenshots and videos."""
from __future__ import annotations

from abc import ABC, abstractmethod
import logging
import os
from pathlib import Path
from typing import Optional

logger = logging.getLogger("capture-engine.storage")


class IArtifactStorage(ABC):
    """DIP: decouples capture engine from concrete object storage (S3/MinIO vs local disk)."""

    @abstractmethod
    def upload(self, storage_key: str, data: bytes, content_type: str) -> None: ...


class LocalArtifactStorage(IArtifactStorage):
    """Fallback storage that writes artifacts to local disk for dev/testing."""

    def __init__(self, base_dir: str = "/tmp/veridt_artifacts") -> None:
        self._base_dir = Path(base_dir)

    def upload(self, storage_key: str, data: bytes, content_type: str) -> None:
        target = self._base_dir / storage_key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        logger.info("Saved artifact locally: %s (%d bytes, %s)", target, len(data), content_type)


class S3ArtifactStorage(IArtifactStorage):
    """Uploads captured artifacts directly to S3-compatible storage (MinIO, R2, B2, AWS S3)."""

    def __init__(
        self,
        endpoint_url: str,
        access_key: str,
        secret_key: str,
        bucket: str,
        region: str = "us-east-1",
    ) -> None:
        import boto3
        from botocore.client import Config

        self._bucket = bucket
        config_kwargs = {
            "signature_version": "s3v4",
            "s3": {"addressing_style": "path"},
        }
        try:
            s3_config = Config(
                **config_kwargs,
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            )
        except TypeError:
            s3_config = Config(**config_kwargs)

        self._client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=region,
            config=s3_config,
        )

    def upload(self, storage_key: str, data: bytes, content_type: str) -> None:
        self._client.put_object(
            Bucket=self._bucket,
            Key=storage_key,
            Body=data,
            ContentType=content_type,
        )
        logger.info(
            "Uploaded artifact to s3://%s/%s (%d bytes, %s)",
            self._bucket,
            storage_key,
            len(data),
            content_type,
        )


def build_artifact_storage_from_env() -> IArtifactStorage:
    endpoint = (os.getenv("S3_ENDPOINT_URL") or "").strip()
    access_key = (os.getenv("S3_ACCESS_KEY") or "").strip()
    secret_key = (os.getenv("S3_SECRET_KEY") or "").strip()
    bucket = (os.getenv("S3_BUCKET") or os.getenv("S3_BUCKET_SHARED") or "veridt-evidences").strip()
    region = (os.getenv("S3_REGION") or "us-east-1").strip()

    if endpoint and access_key and secret_key:
        logger.info("Using S3ArtifactStorage (endpoint=%s, bucket=%s)", endpoint, bucket)
        return S3ArtifactStorage(
            endpoint_url=endpoint,
            access_key=access_key,
            secret_key=secret_key,
            bucket=bucket,
            region=region,
        )

    local_dir = (os.getenv("LOCAL_ARTIFACTS_DIR") or "/tmp/veridt_artifacts").strip()
    logger.info("S3 not configured; using LocalArtifactStorage (%s)", local_dir)
    return LocalArtifactStorage(base_dir=local_dir)
