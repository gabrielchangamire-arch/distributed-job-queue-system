"""Worker poll loop, written so it's easy to step through and unit test.

Behavior on a received message:
  1. Look up the job in the store. If missing, drop the message (poison/stale).
  2. Mark in_progress.
  3. Run the handler.
  4. On success: mark completed, delete the message.
  5. On failure: increment retry_count.
       If retry_count <= max_retries: requeue the message (delete + send),
         leaving status as pending so it shows up as a retry attempt.
       Else: mark failed, delete the message (terminal).

This gives us at-least-once semantics with bounded retries. Idempotency
of the actual work is the handler's job; for these demo handlers it is
trivially safe.
"""
from __future__ import annotations

import logging
import signal
import time
from typing import Callable

from app.config import get_settings
from app.job_processing import JobExecutionError, process
from app.queue import get_queue
from app.queue.interface import QueueClient, QueueMessage
from app.schemas import JobStatus
from app.store import get_store
from app.store.interface import JobStore

log = logging.getLogger(__name__)


class Worker:
    def __init__(
        self,
        store: JobStore | None = None,
        queue: QueueClient | None = None,
        poll_interval: float | None = None,
    ) -> None:
        settings = get_settings()
        self.store = store or get_store()
        self.queue = queue or get_queue()
        self.poll_interval = poll_interval if poll_interval is not None else settings.worker_poll_interval_seconds
        self._stop = False

    def stop(self) -> None:
        self._stop = True

    def _handle_message(self, msg: QueueMessage) -> None:
        job_id = msg.body.get("job_id")
        if not job_id:
            log.warning("worker.bad_message body=%s", msg.body)
            self.queue.delete(msg.receipt_handle)
            return

        job = self.store.get(job_id)
        if job is None:
            log.warning("worker.unknown_job id=%s", job_id)
            self.queue.delete(msg.receipt_handle)
            return

        log.info("worker.start id=%s type=%s attempt=%s", job.id, job.type.value, job.retry_count + 1)
        self.store.update_status(job.id, status=JobStatus.in_progress)

        try:
            result = process(job.type, job.payload)
        except JobExecutionError as exc:
            self._on_failure(job_id=job.id, retry_count=job.retry_count, max_retries=job.max_retries, error=str(exc))
            self.queue.delete(msg.receipt_handle)
            return
        except Exception as exc:  # unexpected: still retry
            self._on_failure(
                job_id=job.id,
                retry_count=job.retry_count,
                max_retries=job.max_retries,
                error=f"unexpected: {exc!r}",
            )
            self.queue.delete(msg.receipt_handle)
            return

        self.store.update_status(job.id, status=JobStatus.completed, result=result)
        self.queue.delete(msg.receipt_handle)
        log.info("worker.done id=%s", job.id)

    def _on_failure(self, *, job_id: str, retry_count: int, max_retries: int, error: str) -> None:
        next_count = retry_count + 1
        if next_count <= max_retries:
            self.store.update_status(
                job_id,
                status=JobStatus.pending,
                error=error,
                retry_count=next_count,
            )
            self.queue.send({"job_id": job_id})
            log.info("worker.retry id=%s attempt=%s/%s err=%s", job_id, next_count, max_retries, error)
        else:
            self.store.update_status(
                job_id,
                status=JobStatus.failed,
                error=error,
                retry_count=next_count,
            )
            log.warning("worker.failed id=%s after=%s attempts err=%s", job_id, next_count, error)

    def run_once(self, max_messages: int = 1, wait_seconds: int = 0) -> int:
        msgs = self.queue.receive(max_messages=max_messages, wait_seconds=wait_seconds)
        for m in msgs:
            self._handle_message(m)
        return len(msgs)

    def run_forever(self, sleep_fn: Callable[[float], None] = time.sleep) -> None:
        signal.signal(signal.SIGINT, lambda *_: self.stop())
        signal.signal(signal.SIGTERM, lambda *_: self.stop())
        log.info("worker.up poll_interval=%ss", self.poll_interval)
        while not self._stop:
            try:
                processed = self.run_once(max_messages=10, wait_seconds=2)
                if processed == 0:
                    sleep_fn(self.poll_interval)
            except Exception:
                log.exception("worker.loop_error")
                sleep_fn(self.poll_interval)
        log.info("worker.down")
