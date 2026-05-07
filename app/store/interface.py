from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any
import uuid

from app.schemas import JobStatus, JobType


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid.uuid4())


class JobRecord:
    """Plain record used by both stores. Avoids leaking ORM/SDK types into routes."""

    __slots__ = (
        "id",
        "type",
        "status",
        "payload",
        "result",
        "error",
        "retry_count",
        "max_retries",
        "idempotency_key",
        "created_at",
        "updated_at",
    )

    def __init__(
        self,
        *,
        id: str,
        type: JobType | str,
        status: JobStatus | str,
        payload: dict,
        retry_count: int,
        max_retries: int,
        created_at: datetime,
        updated_at: datetime,
        result: dict | None = None,
        error: str | None = None,
        idempotency_key: str | None = None,
    ) -> None:
        self.id = id
        self.type = JobType(type) if not isinstance(type, JobType) else type
        self.status = JobStatus(status) if not isinstance(status, JobStatus) else status
        self.payload = payload or {}
        self.retry_count = retry_count
        self.max_retries = max_retries
        self.created_at = created_at
        self.updated_at = updated_at
        self.result = result
        self.error = error
        self.idempotency_key = idempotency_key

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type.value,
            "status": self.status.value,
            "payload": self.payload,
            "result": self.result,
            "error": self.error,
            "retry_count": self.retry_count,
            "max_retries": self.max_retries,
            "idempotency_key": self.idempotency_key,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class JobStore(ABC):
    @abstractmethod
    def health(self) -> str: ...

    @abstractmethod
    def create(self, record: JobRecord) -> None: ...

    @abstractmethod
    def get(self, job_id: str) -> JobRecord | None: ...

    @abstractmethod
    def list(self, limit: int = 100) -> list[JobRecord]: ...

    @abstractmethod
    def find_by_idempotency_key(self, key: str) -> JobRecord | None: ...

    @abstractmethod
    def update_status(
        self,
        job_id: str,
        *,
        status: JobStatus,
        result: dict | None = None,
        error: str | None = None,
        retry_count: int | None = None,
    ) -> JobRecord | None: ...
