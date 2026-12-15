import json
import logging
import time
from typing import Dict, Optional, Protocol

import pika
from pika.exceptions import AMQPError

from app.logging_config import correlation_id_var, log_event

logger = logging.getLogger(__name__)

QUEUE_NAME = "password_recovery_queue"
EVIDENCE_EVENTS_QUEUE = "veridt_events_queue"
DLQ_NAME = "password_recovery_dlq"

MAX_ATTEMPTS = 3
RETRY_INTERVAL = 2


class IEventHandler(Protocol):
    def handle(self, payload: dict) -> None: ...


class EventHandlerRegistry:
    """Registro extensível de handlers por tipo de evento (OCP)."""

    def __init__(self, default_handler: Optional[IEventHandler] = None) -> None:
        self._handlers: Dict[str, IEventHandler] = {}
        self._default_handler = default_handler

    def register(self, event_type: str, handler: IEventHandler) -> None:
        self._handlers[event_type] = handler

    def dispatch(self, payload: dict) -> None:
        event_type = payload.get("eventType") or payload.get("event_type") or payload.get("event")
        handler = self._handlers.get(event_type) if event_type else self._default_handler
        if handler is None:
            handler = self._default_handler
        if handler is None:
            raise ValueError(f"Nenhum handler registrado para o evento: {event_type}")
        handler.handle(payload)


class RabbitMQConsumer:
    def __init__(
        self,
        rabbitmq_url: str,
        handler: Optional[IEventHandler] = None,
        registry: Optional[EventHandlerRegistry] = None,
        queues: Optional[list[str]] = None,
    ) -> None:
        self._rabbitmq_url = rabbitmq_url
        self._registry = registry or EventHandlerRegistry(default_handler=handler)
        self._queues = queues or [QUEUE_NAME, EVIDENCE_EVENTS_QUEUE]

    def start(self) -> None:
        """Conecta ao RabbitMQ e inicia o consumo das filas configuradas com Retry e DLQ."""
        params = pika.URLParameters(self._rabbitmq_url)
        params.connection_attempts = 3
        params.retry_delay = 5
        params.heartbeat = 60

        connection = pika.BlockingConnection(params)

        try:
            channel = connection.channel()

            for q_name in self._queues:
                channel.queue_declare(queue=q_name, durable=True)
            channel.queue_declare(queue=DLQ_NAME, durable=True)

            channel.confirm_delivery()
            channel.basic_qos(prefetch_count=1)

            def send_to_dlq(body, properties, correlation_id):
                dlq_properties = pika.BasicProperties(
                    delivery_mode=2,
                    content_type=(
                        properties.content_type if properties else "application/json"
                    ),
                    correlation_id=correlation_id,
                )
                channel.basic_publish(
                    exchange="",
                    routing_key=DLQ_NAME,
                    body=body,
                    properties=dlq_properties,
                    mandatory=True,
                )
                log_event(
                    logging.ERROR,
                    "message_sent_to_dlq",
                    dlq=DLQ_NAME,
                )

            def callback(ch, method, properties, body):
                raw_corr = (
                    properties.correlation_id
                    if properties and properties.correlation_id
                    else "não informado"
                )
                token_ctx = correlation_id_var.set(raw_corr)

                try:
                    try:
                        payload = json.loads(body.decode("utf-8"))
                        if not isinstance(payload, dict):
                            raise ValueError("O corpo da mensagem deve ser um objeto JSON.")
                    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                        log_event(logging.ERROR, "invalid_rabbitmq_payload")
                        try:
                            send_to_dlq(body, properties, raw_corr)
                            ch.basic_ack(delivery_tag=method.delivery_tag)
                        except AMQPError:
                            ch.basic_nack(delivery_tag=method.delivery_tag, requeue=True)
                            ch.stop_consuming()
                        return

                    correlation_id = (
                        (properties.correlation_id if properties else None)
                        or payload.get("correlationId")
                        or payload.get("correlation_id")
                        or "não informado"
                    )
                    organization_id = (
                        payload.get("organizationId")
                        or payload.get("organization_id")
                    )
                    event_type = (
                        payload.get("eventType")
                        or payload.get("event_type")
                        or "password_recovery"
                    )
                    correlation_id_var.reset(token_ctx)
                    token_ctx = correlation_id_var.set(correlation_id)

                    for attempt in range(1, MAX_ATTEMPTS + 1):
                        try:
                            log_event(
                                logging.INFO,
                                "processing_rabbitmq_message",
                                attempt=attempt,
                                maxAttempts=MAX_ATTEMPTS,
                                eventType=event_type,
                                organization_id=organization_id,
                            )

                            self._registry.dispatch(payload)

                            log_event(
                                logging.INFO,
                                "rabbitmq_message_processed",
                                eventType=event_type,
                                organization_id=organization_id,
                            )
                            ch.basic_ack(delivery_tag=method.delivery_tag)
                            return

                        except Exception as exc:
                            log_event(
                                logging.ERROR,
                                "rabbitmq_message_attempt_failed",
                                attempt=attempt,
                                maxAttempts=MAX_ATTEMPTS,
                                eventType=event_type,
                                organization_id=organization_id,
                                error=str(exc),
                            )
                            if attempt < MAX_ATTEMPTS:
                                time.sleep(RETRY_INTERVAL)

                    try:
                        send_to_dlq(body, properties, correlation_id)
                        ch.basic_ack(delivery_tag=method.delivery_tag)
                    except AMQPError:
                        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=True)
                        ch.stop_consuming()
                finally:
                    correlation_id_var.reset(token_ctx)

            for q_name in self._queues:
                channel.basic_consume(
                    queue=q_name,
                    on_message_callback=callback,
                    auto_ack=False,
                )

            logger.info("Consumidor iniciado nas filas: %s", ", ".join(self._queues))
            channel.start_consuming()

        finally:
            if connection.is_open:
                connection.close()