"""Adaptador S3 / MinIO com Object Lock WORM e URLs pré-assinadas (ADR-016 / ADR-019)."""
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Optional

import boto3
from botocore.client import Config


class IWormStorageAdapter(ABC):
    @abstractmethod
    def download_bytes(self, bucket: str, key: str) -> bytes: ...

    @abstractmethod
    def upload_worm_bytes(
        self,
        bucket: str,
        key: str,
        data: bytes,
        content_type: str,
        sha256_hex: str,
    ) -> None: ...

    @abstractmethod
    def generate_presigned_url(
        self,
        bucket: str,
        key: str,
        download_filename: Optional[str] = None,
        expires_in: Optional[int] = None,
    ) -> str: ...


class S3WormStorageAdapter(IWormStorageAdapter):
    def __init__(
        self,
        endpoint_url: Optional[str],
        access_key: str,
        secret_key: str,
        region_name: str = "us-east-1",
        retention_days: int = 1825,
        presigned_ttl: int = 900,
    ) -> None:
        self._retention_days = retention_days
        self._presigned_ttl = presigned_ttl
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
            region_name=region_name,
            config=s3_config,
        )

    def download_bytes(self, bucket: str, key: str) -> bytes:
        resp = self._client.get_object(Bucket=bucket, Key=key)
        return resp["Body"].read()

    def upload_worm_bytes(
        self,
        bucket: str,
        key: str,
        data: bytes,
        content_type: str,
        sha256_hex: str,
    ) -> None:
        retain_until = datetime.now(timezone.utc) + timedelta(days=self._retention_days)
        put_kwargs = {
            "Bucket": bucket,
            "Key": key,
            "Body": data,
            "ContentType": content_type,
            "Metadata": {"sha256": sha256_hex},
            "ObjectLockMode": "COMPLIANCE",
            "ObjectLockRetainUntilDate": retain_until,
        }
        try:
            self._client.put_object(**put_kwargs)
        except self._client.exceptions.ClientError as exc:
            # Fallback controlado caso bucket local de homologação esteja sem Object Lock habilitado
            error_code = exc.response.get("Error", {}).get("Code", "")
            if error_code in ("InvalidRequest", "NotImplemented", "MalformedXML"):
                put_kwargs.pop("ObjectLockMode", None)
                put_kwargs.pop("ObjectLockRetainUntilDate", None)
                self._client.put_object(**put_kwargs)
            else:
                raise

    def generate_presigned_url(
        self,
        bucket: str,
        key: str,
        download_filename: Optional[str] = None,
        expires_in: Optional[int] = None,
    ) -> str:
        params = {"Bucket": bucket, "Key": key}
        if download_filename:
            params["ResponseContentDisposition"] = f'attachment; filename="{download_filename}"'
        return self._client.generate_presigned_url(
            "get_object",
            Params=params,
            ExpiresIn=expires_in or self._presigned_ttl,
        )