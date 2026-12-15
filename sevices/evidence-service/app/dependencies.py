from functools import lru_cache

from fastapi import Depends

from app.config import Settings, get_settings
from app.database.tenant_router import (
    HybridTenantConnectionRouter,
    ITenantConnectionRouter,
)
from app.db import Database
from app.evidence.worm_storage import IWormStorageAdapter, S3WormStorageAdapter
from app.security import auth
from app.security.token_blacklist import PostgresTokenBlacklist


@lru_cache
def get_database() -> Database:
    return Database(get_settings().database_url)


@lru_cache
def get_tenant_router() -> ITenantConnectionRouter:
    settings = get_settings()
    shared_db = get_database()
    silo_dbs = {
        key: Database(dsn)
        for key, dsn in settings.dedicated_silo_urls.items()
    }
    return HybridTenantConnectionRouter(
        shared_db=shared_db,
        silo_databases=silo_dbs,
        default_bucket=settings.s3_bucket_shared,
    )


@lru_cache
def get_worm_storage() -> IWormStorageAdapter:
    settings = get_settings()
    return S3WormStorageAdapter(
        endpoint_url=settings.s3_endpoint_url,
        access_key=settings.s3_access_key,
        secret_key=settings.s3_secret_key,
        region_name=settings.s3_region,
        retention_days=settings.s3_worm_retention_days,
        presigned_ttl=settings.s3_presigned_ttl_seconds,
    )


def get_token_blacklist(
    db: Database = Depends(get_database),
) -> PostgresTokenBlacklist:
    return PostgresTokenBlacklist(db)


def get_token_verifier(
    settings: Settings = Depends(get_settings),
    blacklist: PostgresTokenBlacklist = Depends(get_token_blacklist),
) -> auth.TokenVerifier:
    return auth.TokenVerifier(
        settings.jwt_secret,
        settings.jwt_algorithm,
        blacklist,
    )