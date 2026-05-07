from app.config import get_settings
from app.queue.interface import QueueClient, QueueMessage
from app.queue.inmemory import InMemoryQueue
from app.queue.sqs_client import SQSQueue

_queue: QueueClient | None = None


def get_queue() -> QueueClient:
    global _queue
    if _queue is None:
        settings = get_settings()
        if settings.local_mode:
            _queue = InMemoryQueue()
        else:
            if not settings.sqs_queue_url:
                raise RuntimeError("SQS_QUEUE_URL must be set when LOCAL_MODE=false")
            _queue = SQSQueue(
                queue_url=settings.sqs_queue_url,
                region=settings.aws_region,
                visibility_timeout=settings.worker_visibility_timeout_seconds,
            )
    return _queue


def reset_queue_for_tests() -> None:
    global _queue
    _queue = None


__all__ = ["QueueClient", "QueueMessage", "get_queue", "reset_queue_for_tests"]
