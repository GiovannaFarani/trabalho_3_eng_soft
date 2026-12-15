from datetime import datetime, timezone
import json
import os
import uuid

from typing import Literal, Optional

import pika
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, HttpUrl

from app.capture.engine import CaptureSessionError, HeadlessCaptureEngine, ICaptureEngine
from app.capture.url_guard import UnsafeCaptureUrlError, validate_capture_url

router = APIRouter(prefix="/api/capture", tags=["Capture Engine"])


class StartCaptureRequest(BaseModel):
    titulo: str
    url_alvo: HttpUrl


class InteractCaptureRequest(BaseModel):
    action: Literal["click", "scroll", "type", "press", "navigate", "back", "forward", "reload"]
    x: Optional[float] = None
    y: Optional[float] = None
    delta_y: Optional[float] = None
    text: Optional[str] = None
    key: Optional[str] = None
    url: Optional[HttpUrl] = None


def get_capture_engine(request: Request) -> ICaptureEngine:
    engine = getattr(request.app.state, "capture_engine", None)
    if engine is not None:
        return engine
    return HeadlessCaptureEngine()


def _publish_event(queue_name: str, payload: dict) -> None:
    rabbitmq_url = os.getenv("RABBITMQ_URL", "amqp://veridt:veridt_password@localhost:5672/")
    params = pika.URLParameters(rabbitmq_url)
    conn = pika.BlockingConnection(params)
    try:
        ch = conn.channel()
        ch.queue_declare(queue=queue_name, durable=True)
        ch.basic_publish(
            exchange="",
            routing_key=queue_name,
            body=json.dumps(payload, default=str),
            properties=pika.BasicProperties(delivery_mode=2),
        )
    finally:
        conn.close()


def _get_router_and_user(request: Request):
    """Recupera usuário autenticado e roteador de banco injetados no app.state."""
    user = request.state.user
    if user["org_role"] not in ("ORG_ADMIN", "RECORDER"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas ORG_ADMIN ou RECORDER podem realizar capturas.",
        )
    return request.app.state.db_router, user


@router.post("/start", status_code=status.HTTP_201_CREATED)
def start_capture(
    body: StartCaptureRequest,
    request: Request,
    engine: ICaptureEngine = Depends(get_capture_engine),
):
    """REQ 08: Inicia sessão de captura reservando 1 crédito com lock transacional (ADR-012/018)."""
    db_router, user = _get_router_and_user(request)
    try:
        target_url = validate_capture_url(str(body.url_alvo))
    except UnsafeCaptureUrlError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    org_id = user["org_id"]
    actor_id = user["sub"]
    cid = getattr(request.state, "correlation_id", str(uuid.uuid4()))
    record_id = f"VRD-2026-{uuid.uuid4().hex[:4].upper()}"
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    db = db_router.get_database_for_tenant(org_id)
    with db.transaction(organization_id=org_id) as cur:
        # Lock pessimista na carteira organizacional para evitar race condition (ADR-012/018)
        cur.execute(
            "SELECT saldo FROM credit_wallets WHERE organization_id = %s FOR UPDATE",
            (org_id,),
        )
        wallet = cur.fetchone()
        if not wallet or wallet["saldo"] < 1:
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail="Saldo insuficiente na carteira da organização.",
            )

        cur.execute(
            "UPDATE credit_wallets SET saldo = saldo - 1, updated_at = NOW() WHERE organization_id = %s",
            (org_id,),
        )
        cur.execute(
            """
            INSERT INTO credit_ledger (organization_id, actor_user_id, delta, tipo, reference_id)
            VALUES (%s, %s, -1, 'CONSUMO', %s)
            """,
            (org_id, actor_id, record_id),
        )
        cur.execute(
            """
            INSERT INTO records (
                id, organization_id, created_by_user_id, titulo, url_alvo,
                data_hora_inicio, detalhes_resumo, status, correlation_id
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'INICIADO', %s)
            """,
            (
                record_id,
                org_id,
                actor_id,
                body.titulo,
                target_url,
                now,
                "Sessão de captura iniciada • 1 crédito reservado",
                cid,
            ),
        )

    try:
        engine.start_session(record_id, org_id, target_url)
    except Exception as exc:
        # Transação compensatória de estorno se o navegador headless falhar ao abrir (ADR-012)
        with db.transaction(organization_id=org_id) as cur:
            cur.execute("UPDATE credit_wallets SET saldo = saldo + 1 WHERE organization_id = %s", (org_id,))
            cur.execute(
                "INSERT INTO credit_ledger (organization_id, actor_user_id, delta, tipo, reference_id) VALUES (%s, %s, 1, 'ESTORNO', %s)",
                (org_id, actor_id, record_id),
            )
            cur.execute(
                "UPDATE records SET status = 'FALHA', detalhes_resumo = 'Falha ao iniciar navegador • 1 crédito devolvido' WHERE id = %s",
                (record_id,),
            )
        status_code = status.HTTP_503_SERVICE_UNAVAILABLE if isinstance(exc, CaptureSessionError) else 500
        raise HTTPException(status_code=status_code, detail=f"Falha ao iniciar sessão de captura; crédito estornado. ({exc})") from exc

    return {"record_id": record_id, "status": "INICIADO", "correlation_id": cid}


@router.get("/{record_id}/preview")
def get_capture_preview(
    record_id: str,
    request: Request,
    engine: ICaptureEngine = Depends(get_capture_engine),
):
    """Retorna um frame JPEG ao vivo do navegador headless para pré-visualização no portal."""
    _get_router_and_user(request)
    frame = engine.get_preview_frame(record_id)
    if frame is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pré-visualização ao vivo indisponível para esta sessão.",
        )
    jpeg_bytes, current_url = frame
    return Response(
        content=jpeg_bytes,
        media_type="image/jpeg",
        headers={
            "Cache-Control": "no-store",
            "X-Current-URL": current_url,
        },
    )


@router.post("/{record_id}/interact")
def interact_capture(
    record_id: str,
    body: InteractCaptureRequest,
    request: Request,
    engine: ICaptureEngine = Depends(get_capture_engine),
):
    """Encaminha cliques, rolagem, digitação e navegação para o navegador headless ativo."""
    _get_router_and_user(request)
    safe_url: Optional[str] = None
    if body.action == "navigate":
        if not body.url:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="URL obrigatória para navegação.")
        try:
            safe_url = validate_capture_url(str(body.url))
        except UnsafeCaptureUrlError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    try:
        current_url = engine.interact(
            record_id,
            body.action,
            x=body.x,
            y=body.y,
            delta_y=body.delta_y,
            text=body.text,
            key=body.key,
            url=safe_url,
        )
    except CaptureSessionError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Falha ao interagir com a página: {exc}") from exc

    return {"record_id": record_id, "current_url": current_url}


@router.post("/{record_id}/screenshot")
def capture_screenshot(
    record_id: str,
    request: Request,
    engine: ICaptureEngine = Depends(get_capture_engine),
):
    """REQ 11: Captura screenshot, calcula SHA-256 na origem e dispara notificação."""
    db_router, user = _get_router_and_user(request)
    org_id = user["org_id"]
    cid = getattr(request.state, "correlation_id", str(uuid.uuid4()))
    db = db_router.get_database_for_tenant(org_id)

    with db.transaction(organization_id=org_id) as cur:
        cur.execute(
            "SELECT id, url_alvo, status FROM records WHERE id = %s AND organization_id = %s",
            (record_id, org_id),
        )
        rec = cur.fetchone()
        if not rec:
            raise HTTPException(status_code=404, detail="Registro não encontrado.")

        artifact = engine.capture_screenshot(record_id, org_id, rec["url_alvo"])
        cur.execute(
            """
            INSERT INTO record_artifacts (record_id, tipo, nome_arquivo, tamanho_bytes, sha256_hash, storage_key)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (record_id, artifact.tipo, artifact.nome_arquivo, artifact.tamanho_bytes, artifact.sha256_hash, artifact.storage_key),
        )
        cur.execute(
            "UPDATE records SET num_imagens = num_imagens + 1 WHERE id = %s",
            (record_id,),
        )

    _publish_event(
        os.getenv("EVENTS_QUEUE") or os.getenv("EVIDENCE_PROCESSING_QUEUE", "veridt_events_queue"),
        {
            "event": "screenshot_captured",
            "recordId": record_id,
            "record_id": record_id,
            "organizationId": org_id,
            "organization_id": org_id,
            "email": user.get("email"),
            "nome": user.get("nome"),
            "sha256_hash": artifact.sha256_hash,
            "correlationId": cid,
        },
    )
    return {"record_id": record_id, "artifact": artifact.nome_arquivo, "sha256_hash": artifact.sha256_hash}


@router.post("/{record_id}/finish-video")
def finish_video(
    record_id: str,
    request: Request,
    engine: ICaptureEngine = Depends(get_capture_engine),
):
    """REQ 09: Conclui gravação de vídeo e envia para consolidação (PDF/ZIP + E-mail)."""
    db_router, user = _get_router_and_user(request)
    org_id = user["org_id"]
    actor_id = user["sub"]
    cid = getattr(request.state, "correlation_id", str(uuid.uuid4()))
    db = db_router.get_database_for_tenant(org_id)

    try:
        with db.transaction(organization_id=org_id) as cur:
            cur.execute(
                "SELECT id, url_alvo, data_hora_inicio FROM records WHERE id = %s AND organization_id = %s",
                (record_id, org_id),
            )
            rec = cur.fetchone()
            if not rec:
                raise HTTPException(status_code=404, detail="Registro não encontrado.")

            now = datetime.now(timezone.utc).replace(tzinfo=None)
            duration = max(int((now - rec["data_hora_inicio"]).total_seconds()), 1)
            artifact = engine.finish_video_recording(record_id, org_id, rec["url_alvo"], duration)

            cur.execute(
                """
                INSERT INTO record_artifacts (record_id, tipo, nome_arquivo, tamanho_bytes, sha256_hash, storage_key)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (record_id, artifact.tipo, artifact.nome_arquivo, artifact.tamanho_bytes, artifact.sha256_hash, artifact.storage_key),
            )
            cur.execute(
                """
                UPDATE records
                SET status = 'PROCESSANDO', data_hora_fim = %s, duracao_segundos = %s,
                    num_videos = num_videos + 1, sha256_hash = %s,
                    detalhes_resumo = 'Gerando pacote ZIP • Verificação em andamento'
                WHERE id = %s
                """,
                (now, duration, artifact.sha256_hash, record_id),
            )
    except HTTPException:
        raise
    except Exception as exc:
        engine.abort_session(record_id)
        # Transação compensatória de estorno (ADR-012)
        with db.transaction(organization_id=org_id) as cur:
            cur.execute("UPDATE credit_wallets SET saldo = saldo + 1 WHERE organization_id = %s", (org_id,))
            cur.execute(
                "INSERT INTO credit_ledger (organization_id, actor_user_id, delta, tipo, reference_id) VALUES (%s, %s, 1, 'ESTORNO', %s)",
                (org_id, actor_id, record_id),
            )
            cur.execute(
                "UPDATE records SET status = 'FALHA', detalhes_resumo = 'Falha na captura • 1 crédito devolvido' WHERE id = %s",
                (record_id,),
            )
        raise HTTPException(status_code=500, detail=f"Falha na gravação; crédito estornado. ({exc})")

    _publish_event(
        os.getenv("EVENTS_QUEUE") or os.getenv("EVIDENCE_PROCESSING_QUEUE", "veridt_events_queue"),
        {
            "event": "capture_finished",
            "recordId": record_id,
            "record_id": record_id,
            "organizationId": org_id,
            "organization_id": org_id,
            "email": user.get("email"),
            "nome": user.get("nome"),
            "sha256_hash": artifact.sha256_hash,
            "correlationId": cid,
        },
    )
    return {"record_id": record_id, "status": "PROCESSANDO", "sha256_hash": artifact.sha256_hash}
