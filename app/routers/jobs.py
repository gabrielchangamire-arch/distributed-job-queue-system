import logging

from fastapi import APIRouter, HTTPException, Query, status

from app.config import get_settings
from app.queue import get_queue
from app.schemas import JobAccepted, JobCreate, JobOut, JobStatus
from app.store import get_store
from app.store.interface import JobRecord, new_id, utcnow

router = APIRouter(prefix="/jobs", tags=["jobs"])
log = logging.getLogger(__name__)


@router.post("", response_model=JobAccepted, status_code=status.HTTP_202_ACCEPTED)
def submit_job(payload: JobCreate) -> JobAccepted:
    settings = get_settings()
    store = get_store()

    if payload.idempotency_key:
        existing = store.find_by_idempotency_key(payload.idempotency_key)
        if existing is not None:
            log.info("job.idempotent.replay key=%s id=%s", payload.idempotency_key, existing.id)
            return JobAccepted(id=existing.id, status=existing.status, idempotent_replay=True)

    now = utcnow()
    record = JobRecord(
        id=new_id(),
        type=payload.type,
        status=JobStatus.pending,
        payload=payload.payload,
        retry_count=0,
        max_retries=payload.max_retries if payload.max_retries is not None else settings.max_retries,
        idempotency_key=payload.idempotency_key,
        created_at=now,
        updated_at=now,
    )
    store.create(record)

    queue = get_queue()
    queue.send({"job_id": record.id})

    log.info("job.submitted id=%s type=%s", record.id, record.type.value)
    return JobAccepted(id=record.id, status=record.status, idempotent_replay=False)


@router.get("", response_model=list[JobOut])
def list_jobs(limit: int = Query(default=50, ge=1, le=500)) -> list[JobOut]:
    items = get_store().list(limit=limit)
    return [JobOut(**item.to_dict()) for item in items]


@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: str) -> JobOut:
    record = get_store().get(job_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job not found")
    return JobOut(**record.to_dict())
