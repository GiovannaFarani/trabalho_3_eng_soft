from app.config import get_settings
from app.logging_config import configure_logging
from app.main import build_event_registry
from app.notifications.rabbitmq_consumer import RabbitMQConsumer


def main() -> None:
    configure_logging("evidence-notification-worker")
    settings = get_settings()
    registry = build_event_registry()

    consumer = RabbitMQConsumer(
        rabbitmq_url=settings.rabbitmq_url,
        registry=registry,
    )
    consumer.start()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass