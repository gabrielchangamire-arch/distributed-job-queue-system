"""End-to-end test using moto to mock SQS and DynamoDB.

Validates that the real boto3 code paths work: API submits to SQS,
worker pulls from SQS, store persists to DynamoDB.
"""
import boto3
import pytest
from moto import mock_aws

from app import queue as queue_pkg
from app import store as store_pkg
from app.config import get_settings
from app.queue.sqs_client import SQSQueue
from app.store.dynamodb_store import DynamoDBJobStore


@pytest.fixture
def aws_env(monkeypatch):
    monkeypatch.setenv("LOCAL_MODE", "false")
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    monkeypatch.setenv("DYNAMODB_TABLE", "jobs-test")
    get_settings.cache_clear()
    queue_pkg.reset_queue_for_tests()
    store_pkg.reset_store_for_tests()
    yield
    get_settings.cache_clear()
    queue_pkg.reset_queue_for_tests()
    store_pkg.reset_store_for_tests()


@mock_aws
def test_sqs_roundtrip(aws_env, monkeypatch):
    sqs = boto3.client("sqs", region_name="us-east-1")
    queue_url = sqs.create_queue(QueueName="jobs-test")["QueueUrl"]
    monkeypatch.setenv("SQS_QUEUE_URL", queue_url)
    get_settings.cache_clear()

    q = SQSQueue(queue_url=queue_url, region="us-east-1", visibility_timeout=10)
    q.send({"job_id": "abc"})

    msgs = q.receive(max_messages=1, wait_seconds=0)
    assert len(msgs) == 1
    assert msgs[0].body == {"job_id": "abc"}

    q.delete(msgs[0].receipt_handle)
    assert q.receive(max_messages=1, wait_seconds=0) == []


@mock_aws
def test_dynamodb_create_and_get(aws_env):
    DynamoDBJobStore.create_table("jobs-test", region="us-east-1")
    store = DynamoDBJobStore(table_name="jobs-test", region="us-east-1")

    from app.schemas import JobStatus, JobType
    from app.store.interface import JobRecord, new_id, utcnow

    rec = JobRecord(
        id=new_id(),
        type=JobType.echo,
        status=JobStatus.pending,
        payload={"x": 1},
        retry_count=0,
        max_retries=3,
        idempotency_key="key-1",
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    store.create(rec)

    fetched = store.get(rec.id)
    assert fetched is not None
    assert fetched.id == rec.id
    assert fetched.payload == {"x": 1}
    assert fetched.status == JobStatus.pending

    by_idem = store.find_by_idempotency_key("key-1")
    assert by_idem is not None
    assert by_idem.id == rec.id


@mock_aws
def test_dynamodb_update_status(aws_env):
    DynamoDBJobStore.create_table("jobs-test", region="us-east-1")
    store = DynamoDBJobStore(table_name="jobs-test", region="us-east-1")

    from app.schemas import JobStatus, JobType
    from app.store.interface import JobRecord, new_id, utcnow

    rec = JobRecord(
        id=new_id(),
        type=JobType.echo,
        status=JobStatus.pending,
        payload={},
        retry_count=0,
        max_retries=3,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    store.create(rec)

    updated = store.update_status(rec.id, status=JobStatus.completed, result={"ok": True})
    assert updated.status == JobStatus.completed
    assert updated.result == {"ok": True}
