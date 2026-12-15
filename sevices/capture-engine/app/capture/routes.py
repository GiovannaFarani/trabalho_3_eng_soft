import asyncio
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
import uuid

from typing import Literal, Optional

import jwt
import pika
from fastapi import APIRouter, Depends, HTTPException, Request, Response, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, HttpUrl

from app.capture.engine import CaptureSessionError, HeadlessCaptureEngine, ICaptureEngine
from app.capture.url_guard import UnsafeCaptureUrlError, validate_capture_url

logger = logging.getLogger("capture-engine.routes")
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


def _publish_event(queue_name: str, payload: dict) -> bool:
    rabbitmq_url = (os.getenv("RABBITMQ_URL") or "").strip()
    if not rabbitmq_url:
        logger.warning("RABBITMQ_URL not configured; skipping publish to %s", queue_name)
        return False
    try:
        params = pika.URLParameters(rabbitmq_url)
        params.socket_timeout = 5
        params.blocked_connection_timeout = 5
        params.connection_attempts = 1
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
        return True
    except Exception as exc:
        logger.warning("Failed to publish event to RabbitMQ queue %s: %s", queue_name, exc)
        return False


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
        logger.exception("Error interacting with capture session %s (action=%s)", record_id, body.action)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Falha ao interagir com a página: {exc}") from exc

    return {"record_id": record_id, "current_url": current_url}


@router.websocket("/{record_id}/ws")
async def capture_websocket_stream(websocket: WebSocket, record_id: str):
    """WebSocket bidirecional: envia frames JPEG sob demanda (change-detection) e recebe interações."""
    token = (websocket.query_params.get("token") or "").strip()
    if not token:
        await websocket.close(code=4401, reason="Token não fornecido.")
        return

    try:
        payload = jwt.decode(
            token,
            os.getenv("JWT_SECRET", "troque-por-um-segredo-forte"),
            algorithms=[os.getenv("JWT_ALGORITHM", "HS256")],
        )
    except jwt.PyJWTError:
        await websocket.close(code=4401, reason="Token inválido ou expirado.")
        return

    if payload.get("org_role") not in ("ORG_ADMIN", "RECORDER"):
        await websocket.close(code=4403, reason="Permissão insuficiente.")
        return

    engine: ICaptureEngine = getattr(websocket.app.state, "capture_engine", None) or HeadlessCaptureEngine()
    await websocket.accept()

    last_frame_digest: Optional[bytes] = None
    last_sent_url: Optional[str] = None
    stop_event = asyncio.Event()
    send_lock = asyncio.Lock()

    async def safe_send_json(msg: dict) -> None:
        async with send_lock:
            await websocket.send_json(msg)

    async def push_frame(force: bool = False) -> bool:
        nonlocal last_frame_digest, last_sent_url
        frame = await asyncio.to_thread(engine.get_preview_frame, record_id)
        if frame is None:
            return False
        jpeg_bytes, current_url = frame
        digest = hashlib.md5(jpeg_bytes).digest()
        async with send_lock:
            if force or digest != last_frame_digest:
                last_frame_digest = digest
                await websocket.send_bytes(jpeg_bytes)
            if current_url and current_url != last_sent_url:
                last_sent_url = current_url
                await websocket.send_json({"type": "url", "current_url": current_url})
        return True

    async def frame_loop() -> None:
        # Push initial frame immediately on connect
        try:
            await push_frame(force=True)
        except Exception:
            return
        while not stop_event.is_set():
            try:
                ok = await push_frame(force=False)
                await asyncio.sleep(0.2 if ok else 0.4)
            except (WebSocketDisconnect, RuntimeError):
                break
            except Exception:
                logger.debug("Transient error in WebSocket frame_loop for %s", record_id, exc_info=True)
                await asyncio.sleep(0.5)

    sender_task = asyncio.create_task(frame_loop())
    try:
        while True:
            raw = await websocket.receive_text()
            data = json.loads(raw)
            action = str(data.get("action") or "")
            safe_url: Optional[str] = None
            if action == "navigate":
                raw_url = str(data.get("url") or "").strip()
                if not raw_url:
                    continue
                try:
                    safe_url = validate_capture_url(raw_url)
                except UnsafeCaptureUrlError as exc:
                    await safe_send_json({"type": "error", "detail": str(exc)})
                    continue

            try:
                current_url = await asyncio.to_thread(
                    engine.interact,
                    record_id,
                    action,
                    x=data.get("x"),
                    y=data.get("y"),
                    delta_y=data.get("delta_y"),
                    text=data.get("text"),
                    key=data.get("key"),
                    url=safe_url,
                )
                if current_url and current_url != last_sent_url:
                    last_sent_url = current_url
                    await safe_send_json({"type": "url", "current_url": current_url})
                await push_frame(force=True)
            except Exception as exc:
                await safe_send_json({"type": "error", "detail": str(exc)})
    except WebSocketDisconnect:
        pass
    finally:
        stop_event.set()
        sender_task.cancel()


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

    try:
        artifact = engine.capture_screenshot(record_id, org_id, rec["url_alvo"])
    except CaptureSessionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    with db.transaction(organization_id=org_id) as cur:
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
            "eventType": "screenshot_captured",
            "event_type": "screenshot_captured",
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

    with db.transaction(organization_id=org_id) as cur:
        cur.execute(
            "SELECT id, url_alvo, data_hora_inicio, status, sha256_hash FROM records WHERE id = %s AND organization_id = %s",
            (record_id, org_id),
        )
        rec = cur.fetchone()
        if not rec:
            raise HTTPException(status_code=404, detail="Registro não encontrado.")

    if rec["status"] in ("PROCESSANDO", "CONCLUIDO"):
        return {
            "record_id": record_id,
            "status": rec["status"],
            "sha256_hash": rec.get("sha256_hash"),
        }

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    duration = max(int((now - rec["data_hora_inicio"]).total_seconds()), 1)

    try:
        artifact = engine.finish_video_recording(record_id, org_id, rec["url_alvo"], duration)
    except Exception as exc:
        logger.exception("Error finishing video recording for session %s", record_id)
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

    with db.transaction(organization_id=org_id) as cur:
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

    _publish_event(
        os.getenv("EVENTS_QUEUE") or os.getenv("EVIDENCE_PROCESSING_QUEUE", "veridt_events_queue"),
        {
            "event": "capture_finished",
            "eventType": "capture_finished",
            "event_type": "capture_finished",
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
