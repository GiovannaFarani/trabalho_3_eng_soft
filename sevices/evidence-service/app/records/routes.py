from fastapi import APIRouter, Depends, HTTPException, status

from app.database.tenant_router import ITenantConnectionRouter
from app.dependencies import get_tenant_router, get_worm_storage
from app.evidence.worm_storage import IWormStorageAdapter
from app.security.auth import AuthenticatedUser, get_current_user

router = APIRouter(
    prefix="/api/records",
    tags=["Records"],
)


def _require_org_context(user: AuthenticatedUser) -> str:
    if not user.org_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Token sem contexto organizacional (org_id).",
        )
    return user.org_id


@router.get("/")
def listar_records(
    user: AuthenticatedUser = Depends(get_current_user),
    router_db: ITenantConnectionRouter = Depends(get_tenant_router),
):
    """REQ 12 + NR2/NR3: Lista todos os registros da organização do usuário autenticado."""
    org_id = _require_org_context(user)

    with router_db.tenant_transaction(org_id) as cursor:
        cursor.execute(
            """
            SELECT r.id,
                   r.organization_id::text AS organization_id,
                   r.created_by_user_id::text AS created_by_user_id,
                   r.titulo,
                   r.url_alvo,
                   r.data_hora_inicio,
                   r.data_hora_fim,
                   r.duracao_segundos,
                   r.num_imagens,
                   r.num_videos,
                   r.detalhes_resumo,
                   r.status,
                   r.arquivo_zip_nome,
                   r.arquivo_zip_tamanho_bytes,
                   r.sha256_hash,
                   (r.tsa_timestamp_token IS NOT NULL) AS has_tsa_token,
                   r.correlation_id
            FROM records r
            WHERE r.organization_id = %s::uuid
            ORDER BY r.data_hora_inicio DESC
            """,
            (org_id,),
        )
        registros = list(cursor.fetchall())

    # Enriquece com o nome do responsável a partir do Control Plane (funciona tanto em SHARED_POOL quanto DEDICATED_SILO)
    user_ids = list({r["created_by_user_id"] for r in registros if r.get("created_by_user_id")})
    names_by_id = {}
    if user_ids:
        with router_db.control_plane_transaction() as cp_cur:
            cp_cur.execute(
                "SELECT id::text AS id, nome_completo FROM users WHERE id = ANY(%s::uuid[])",
                (user_ids,),
            )
            names_by_id = {row["id"]: row["nome_completo"] for row in cp_cur.fetchall()}

    for reg in registros:
        reg["created_by_name"] = names_by_id.get(reg["created_by_user_id"], "Membro da Organização")

    return registros


@router.get("/{record_id}")
def obter_detalhes_record(
    record_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    router_db: ITenantConnectionRouter = Depends(get_tenant_router),
    storage: IWormStorageAdapter = Depends(get_worm_storage),
):
    """REQ 13 + ADR-020: Retorna metadados completos do Apêndice A, selagem e URLs pré-assinadas."""
    org_id = _require_org_context(user)
    tenant_meta = router_db.resolve_tenant(org_id)

    with router_db.tenant_transaction(org_id) as cursor:
        cursor.execute(
            """
            SELECT id,
                   organization_id::text AS organization_id,
                   created_by_user_id::text AS created_by_user_id,
                   titulo,
                   url_alvo,
                   data_hora_inicio,
                   data_hora_fim,
                   duracao_segundos,
                   num_imagens,
                   num_videos,
                   detalhes_resumo,
                   status,
                   arquivo_zip_nome,
                   arquivo_zip_tamanho_bytes,
                   sha256_hash,
                   tsa_timestamp_token,
                   storage_key,
                   correlation_id
            FROM records
            WHERE id = %s AND organization_id = %s::uuid
            """,
            (record_id, org_id),
        )
        record = cursor.fetchone()
        if not record:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Registro não encontrado na organização.",
            )

        cursor.execute(
            """
            SELECT id::text AS id,
                   tipo,
                   nome_arquivo,
                   tamanho_bytes,
                   sha256_hash,
                   storage_key,
                   captured_at
            FROM record_artifacts
            WHERE record_id = %s
            ORDER BY captured_at ASC
            """,
            (record_id,),
        )
        artefatos = list(cursor.fetchall())

    with router_db.control_plane_transaction() as cp_cur:
        cp_cur.execute(
            """
            SELECT nome_completo, cpf, numero_oab
            FROM users
            WHERE id = %s::uuid
            """,
            (record["created_by_user_id"],),
        )
        owner = cp_cur.fetchone() or {}

    bucket = tenant_meta.storage_bucket
    artefatos_resposta = []
    for art in artefatos:
        preview_url = None
        if art["tipo"] in ("SCREENSHOT", "VIDEO"):
            preview_url = storage.generate_presigned_url(bucket=bucket, key=art["storage_key"])
        artefatos_resposta.append(
            {
                "id": art["id"],
                "tipo": art["tipo"],
                "nome_arquivo": art["nome_arquivo"],
                "tamanho_bytes": art["tamanho_bytes"],
                "sha256_hash": art["sha256_hash"],
                "captured_at": art["captured_at"],
                "preview_url": preview_url,
            }
        )

    has_tsa = bool(record.get("tsa_timestamp_token"))
    is_concluido = record["status"] == "CONCLUIDO"

    return {
        **record,
        "organizacao_nome": tenant_meta.nome,
        "tenancy_mode": tenant_meta.tenancy_mode,
        "responsavel": {
            "nome_completo": owner.get("nome_completo", "Membro da Organização"),
            "cpf": owner.get("cpf"),
            "numero_oab": owner.get("numero_oab"),
        },
        "integridade": {
            "worm_ativo": is_concluido,
            "rfc3161_ativo": has_tsa,
            "pades_ativo": is_concluido,
            "package_sha256": record.get("sha256_hash"),
        },
        "artefatos": artefatos_resposta,
    }


@router.get("/{record_id}/report")
def obter_relatorio_forense(
    record_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    router_db: ITenantConnectionRouter = Depends(get_tenant_router),
    storage: IWormStorageAdapter = Depends(get_worm_storage),
):
    """REQ 14: Retorna URL pré-assinada do Relatório PDF Forense assinado em PAdES."""
    org_id = _require_org_context(user)
    tenant_meta = router_db.resolve_tenant(org_id)

    with router_db.tenant_transaction(org_id) as cursor:
        cursor.execute(
            """
            SELECT r.status, a.nome_arquivo, a.storage_key, a.sha256_hash, a.tamanho_bytes
            FROM records r
            LEFT JOIN record_artifacts a
              ON a.record_id = r.id AND a.tipo = 'RELATORIO_PDF'
            WHERE r.id = %s AND r.organization_id = %s::uuid
            """,
            (record_id, org_id),
        )
        row = cursor.fetchone()

    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Registro não encontrado na organização.")
    if row["status"] != "CONCLUIDO" or not row.get("storage_key"):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "O relatório PDF forense ainda está em processamento ou indisponível.",
        )

    download_url = storage.generate_presigned_url(
        bucket=tenant_meta.storage_bucket,
        key=row["storage_key"],
        download_filename=row["nome_arquivo"],
    )
    return {
        "record_id": record_id,
        "filename": row["nome_arquivo"],
        "sha256_hash": row["sha256_hash"],
        "tamanho_bytes": row["tamanho_bytes"],
        "download_url": download_url,
    }


@router.get("/{record_id}/zip")
def obter_pacote_zip(
    record_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    router_db: ITenantConnectionRouter = Depends(get_tenant_router),
    storage: IWormStorageAdapter = Depends(get_worm_storage),
):
    """REQ 15: Retorna URL pré-assinada do Pacote ZIP Imutável no Object Storage WORM."""
    org_id = _require_org_context(user)
    tenant_meta = router_db.resolve_tenant(org_id)

    with router_db.tenant_transaction(org_id) as cursor:
        cursor.execute(
            """
            SELECT status, arquivo_zip_nome, arquivo_zip_tamanho_bytes, sha256_hash, storage_key
            FROM records
            WHERE id = %s AND organization_id = %s::uuid
            """,
            (record_id, org_id),
        )
        row = cursor.fetchone()

    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Registro não encontrado na organização.")
    if row["status"] != "CONCLUIDO" or not row.get("storage_key"):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "O pacote ZIP de evidências ainda está em processamento ou indisponível.",
        )

    filename = row["arquivo_zip_nome"] or f"veridt_evidencia_{record_id}.zip"
    download_url = storage.generate_presigned_url(
        bucket=tenant_meta.storage_bucket,
        key=row["storage_key"],
        download_filename=filename,
    )
    return {
        "record_id": record_id,
        "filename": filename,
        "sha256_hash": row["sha256_hash"],
        "tamanho_bytes": row["arquivo_zip_tamanho_bytes"],
        "download_url": download_url,
    }


@router.get("/verify/{sha256_hash}")
def verificar_integridade_publica(
    sha256_hash: str,
    router_db: ITenantConnectionRouter = Depends(get_tenant_router),
):
    """REQ 14: Verificação pública e independente de integridade por hash SHA-256."""
    normalized_hash = sha256_hash.strip().lower()
    if len(normalized_hash) != 64 or any(c not in "0123456789abcdef" for c in normalized_hash):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Hash SHA-256 inválido. Informe 64 caracteres hexadecimais.",
        )

    with router_db.control_plane_transaction() as cursor:
        cursor.execute(
            """
            SELECT id, titulo, url_alvo, status, data_hora_inicio, data_hora_fim,
                   sha256_hash, timestamp_token
            FROM records
            WHERE LOWER(sha256_hash) = %s
            LIMIT 1
            """,
            (normalized_hash,),
        )
        row = cursor.fetchone()

    if not row:
        return {
            "verified": False,
            "sha256_hash": normalized_hash,
            "message": "Nenhum registro autenticado encontrado para o hash informado.",
        }

    return {
        "verified": row["status"] == "CONCLUIDO",
        "record_id": row["id"],
        "titulo": row["titulo"],
        "url_alvo": row["url_alvo"],
        "status": row["status"],
        "data_hora_inicio": row["data_hora_inicio"].isoformat() if row.get("data_hora_inicio") else None,
        "data_hora_fim": row["data_hora_fim"].isoformat() if row.get("data_hora_fim") else None,
        "sha256_hash": row["sha256_hash"],
        "timestamp_token": row.get("timestamp_token"),
    }