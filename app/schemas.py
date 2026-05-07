from datetime import datetime
import enum

from pydantic import BaseModel, ConfigDict, Field


class JobStatus(str, enum.Enum):
    pending = "pending"
    in_progress = "in_progress"
    completed = "completed"
    failed = "failed"


class JobType(str, enum.Enum):
    echo = "echo"
    sleep = "sleep"
    fail = "fail"
    factorial = "factorial"


class JobCreate(BaseModel):
    type: JobType
    payload: dict = Field(default_factory=dict)
    idempotency_key: str | None = Field(default=None, max_length=128)
    max_retries: int | None = Field(default=None, ge=0, le=10)


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    type: JobType
    status: JobStatus
    payload: dict
    result: dict | None = None
    error: str | None = None
    retry_count: int
    max_retries: int
    idempotency_key: str | None = None
    created_at: datetime
    updated_at: datetime


class JobAccepted(BaseModel):
    id: str
    status: JobStatus
    idempotent_replay: bool = False


class HealthOut(BaseModel):
    status: str
    queue: str
    store: str
    mode: str
