"""Worker behavior: happy path, retry, terminal failure, unknown jobs."""
from app.queue import get_queue
from app.queue.inmemory import InMemoryQueue
from app.schemas import JobStatus, JobType
from app.store import get_store
from app.store.interface import JobRecord, new_id, utcnow
from worker.runner import Worker


def _seed_job(job_type: JobType, payload: dict | None = None, max_retries: int = 3) -> str:
    store = get_store()
    queue = get_queue()
    now = utcnow()
    rec = JobRecord(
        id=new_id(),
        type=job_type,
        status=JobStatus.pending,
        payload=payload or {},
        retry_count=0,
        max_retries=max_retries,
        created_at=now,
        updated_at=now,
    )
    store.create(rec)
    queue.send({"job_id": rec.id})
    return rec.id


def test_worker_completes_echo_job():
    job_id = _seed_job(JobType.echo, {"hi": "there"})
    Worker().run_once()

    final = get_store().get(job_id)
    assert final.status == JobStatus.completed
    assert final.result == {"echo": {"hi": "there"}}
    assert final.error is None


def test_worker_retries_failures_and_eventually_marks_failed():
    job_id = _seed_job(JobType.fail, {"reason": "nope"}, max_retries=2)

    w = Worker()
    # Initial attempt -> retry queued (pending, retry_count=1)
    w.run_once()
    rec = get_store().get(job_id)
    assert rec.status == JobStatus.pending
    assert rec.retry_count == 1
    assert rec.error == "nope"

    # Second attempt -> retry queued (retry_count=2)
    w.run_once()
    rec = get_store().get(job_id)
    assert rec.status == JobStatus.pending
    assert rec.retry_count == 2

    # Third attempt -> exceeds max_retries, mark failed
    w.run_once()
    rec = get_store().get(job_id)
    assert rec.status == JobStatus.failed
    assert rec.retry_count == 3
    assert rec.error == "nope"

    # No more messages should remain
    assert isinstance(get_queue(), InMemoryQueue)
    assert get_queue().depth() == 0


def test_worker_drops_unknown_job_id():
    queue = get_queue()
    queue.send({"job_id": "does-not-exist"})
    processed = Worker().run_once()
    assert processed == 1
    assert queue.depth() == 0  # message was deleted, no exception raised


def test_worker_drops_malformed_message():
    queue = get_queue()
    queue.send({"not_a_job": True})
    processed = Worker().run_once()
    assert processed == 1
    assert queue.depth() == 0
