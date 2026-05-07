from __future__ import annotations

import threading

from app.schemas import JobStatus
from app.store.interface import JobRecord, JobStore, utcnow


class InMemoryJobStore(JobStore):
    """Process-local job store. Used when LOCAL_MODE=true and in tests."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._by_id: dict[str, JobRecord] = {}
        self._by_idem: dict[str, str] = {}

    def health(self) -> str:
        return "ok"

    def create(self, record: JobRecord) -> None:
        with self._lock:
            self._by_id[record.id] = record
            if record.idempotency_key:
                self._by_idem[record.idempotency_key] = record.id

    def get(self, job_id: str) -> JobRecord | None:
        with self._lock:
            return self._by_id.get(job_id)

    def list(self, limit: int = 100) -> list[JobRecord]:
        with self._lock:
            items = list(self._by_id.values())
        items.sort(key=lambda r: r.created_at, reverse=True)
        return items[:limit]

    def find_by_idempotency_key(self, key: str) -> JobRecord | None:
        with self._lock:
            job_id = self._by_idem.get(key)
            return self._by_id.get(job_id) if job_id else None

    def update_status(
        self,
        job_id: str,
        *,
        status: JobStatus,
        result: dict | None = None,
        error: str | None = None,
        retry_count: int | None = None,
    ) -> JobRecord | None:
        with self._lock:
            rec = self._by_id.get(job_id)
            if rec is None:
                return None
            rec.status = status
            if result is not None:
                rec.result = result
            if error is not None:
                rec.error = error
            if retry_count is not None:
                rec.retry_count = retry_count
            rec.updated_at = utcnow()
            return rec
