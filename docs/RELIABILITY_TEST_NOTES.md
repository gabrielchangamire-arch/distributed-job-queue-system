# Reliability Test Notes

This project is more about reliability behavior than UI polish: jobs are accepted by an API, handed to a queue, processed by a worker, and written back to a store. These notes describe the failure paths I wanted to test and what the current suite actually verifies.

## Reliability Areas Under Test

- API accepts work and returns `202` without doing the job inline.
- Worker moves jobs through `pending`, `in_progress`, `completed`, and `failed`.
- Failed jobs retry up to `max_retries`.
- Terminal failures stop retrying and keep the final error.
- Idempotency keys replay the existing job instead of creating another queue message.
- Unknown or malformed queue messages do not crash the worker.
- SQS and DynamoDB client paths work against moto-backed AWS resources.
- Health endpoint reports queue and store status.

## Retry Handling

The worker processes one message at a time through `Worker.run_once`. On success, it stores the result, marks the job `completed`, and deletes the queue message. On a handled or unexpected failure, it increments `retry_count`.

- If `retry_count <= max_retries`, the job goes back to `pending` and another message is queued.
- If the next retry would exceed `max_retries`, the job is marked `failed` and the message is deleted.
- The current tests exercise this with the deliberate `fail` job type and a small retry budget.

This does not prove production throughput or SQS redrive policy behavior. It does prove the project-level retry logic before the AWS service boundary.

## Failure Scenarios

| Scenario | Expected Behavior | Current Coverage |
|---|---|---|
| Job handler succeeds | Job becomes `completed`, result is stored, message is deleted. | Covered in `test_worker_completes_echo_job`. |
| Job handler keeps failing | Job is retried, then marked `failed` after the retry budget is exhausted. | Covered in `test_worker_retries_failures_and_eventually_marks_failed`. |
| Queue message references a missing job | Worker drops the message instead of crashing. | Covered in `test_worker_drops_unknown_job_id`. |
| Queue message is malformed | Worker drops the bad message instead of crashing. | Covered in `test_worker_drops_malformed_message`. |
| Invalid job type submitted to API | Request is rejected by validation. | Covered in `test_invalid_type_rejected`. |
| Factorial payload is invalid | Handler raises `JobExecutionError`. | Covered in `test_factorial_invalid`. |
| Sleep payload is too large | Handler rejects it instead of sleeping too long. | Covered in `test_sleep_bounded`. |

## Idempotency Replay Behavior

`POST /jobs` accepts an optional `idempotency_key`. If the key has already been used, the API returns the existing job ID and `idempotent_replay=true` instead of creating a new job.

The important reliability point is that retries from a client should not accidentally duplicate work. The current API test verifies the same ID is returned for a repeated key. The DynamoDB tests also verify lookup by the idempotency GSI when using the AWS-backed store implementation.

## Queue and Store Edge Cases

- The in-memory queue/store are intentionally simple test doubles for local development and pytest.
- The SQS queue test sends and receives a message through moto-backed SQS, then deletes it.
- The DynamoDB store tests create a job, fetch it by ID, fetch it by idempotency key, and update status/result fields.
- The in-memory local mode is single-process. It is useful for fast tests, but it is not a real distributed local environment across separate API and worker processes.

## Operational Troubleshooting Notes

If a job does not complete, I would check these in order:

1. `GET /health` to see whether the API can reach the queue and store.
2. `GET /jobs/{id}` to inspect `status`, `retry_count`, `max_retries`, `result`, and `error`.
3. Worker logs for `worker.start`, `worker.retry`, `worker.done`, or `worker.failed`.
4. Queue depth / age of oldest message in SQS if running against AWS.
5. DynamoDB row for the job ID, especially if the queue message exists but the worker cannot find the record.
6. Idempotency key reuse if a client sees an old job ID returned on submit.

## Existing Automated Coverage

| Test file | What it verifies |
|---|---|
| `tests/test_jobs_api.py` | Submit, get, list, missing job, idempotency replay, and invalid job type validation. |
| `tests/test_worker.py` | Happy path processing, retry-to-failed path, unknown job IDs, and malformed messages. |
| `tests/test_job_processing.py` | Pure handler behavior for `echo`, `factorial`, `fail`, and bounded `sleep`. |
| `tests/test_sqs_dynamodb.py` | Moto-backed SQS round trip and DynamoDB create/get/update/idempotency lookup paths. |
| `tests/test_health.py` | Health endpoint returns successfully in the configured test environment. |

The GitHub Actions workflow compiles `app` and `worker`, then runs `pytest -q` with `LOCAL_MODE=true` and test AWS credentials for moto. That setup is meant to catch code-level regressions while keeping the suite runnable without real AWS access.

## Gaps I Would Improve Next

- Add a test for queue send failure after a job record is created.
- Add a test for store update failure during worker processing.
- Add LocalStack or moto-server coverage for a closer API/worker cross-process local run.
- Add explicit checks for CloudWatch metric emission if those metrics become part of the acceptance criteria.
- Add load or soak testing only after there is a realistic target workload.
