from __future__ import annotations

import queue
import threading
import uuid

from app.queue.interface import QueueClient, QueueMessage


class InMemoryQueue(QueueClient):
    """Thread-safe in-process queue used for local dev and tests.

    Messages are tracked by receipt handle. `delete` removes them from the
    in-flight set; failure to call `delete` is fine because there's no
    visibility timeout in this fake (the message is already off the queue).
    """

    def __init__(self) -> None:
        self._q: queue.Queue[tuple[str, dict]] = queue.Queue()
        self._inflight: dict[str, dict] = {}
        self._lock = threading.Lock()

    def health(self) -> str:
        return "ok"

    def send(self, body: dict) -> None:
        receipt = str(uuid.uuid4())
        self._q.put((receipt, body))

    def receive(self, max_messages: int = 1, wait_seconds: int = 0) -> list[QueueMessage]:
        out: list[QueueMessage] = []
        for _ in range(max_messages):
            try:
                receipt, body = self._q.get(timeout=wait_seconds) if wait_seconds else self._q.get_nowait()
            except queue.Empty:
                break
            with self._lock:
                self._inflight[receipt] = body
            out.append(QueueMessage(body=body, receipt_handle=receipt))
        return out

    def delete(self, receipt_handle: str) -> None:
        with self._lock:
            self._inflight.pop(receipt_handle, None)

    def depth(self) -> int:
        return self._q.qsize()
