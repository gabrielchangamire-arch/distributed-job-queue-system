# distributed-job-queue-system

A small distributed backend that accepts jobs through an HTTP API, queues them, processes them in a separate worker, and stores results. I built it to make the request/worker split concrete: the API can return quickly, the worker can retry safely, and the same interfaces can run locally or against AWS services like SQS, DynamoDB, and CloudWatch.

[![ci](https://github.com/gabrielchangamire-arch/distributed-job-queue-system/actions/workflows/ci.yml/badge.svg)](https://github.com/gabrielchangamire-arch/distributed-job-queue-system/actions/workflows/ci.yml)

## What it does

- `GET  /health` – liveness, queue + store status
- `POST /jobs` – submit a job (returns 202 + job id)
- `GET  /jobs` – list jobs (debug/ops)
- `GET  /jobs/{id}` – job status, result, retry count

Job types: `echo`, `sleep`, `fail`, `factorial`. The worker picks them up off the queue, runs the handler, retries on failure up to `max_retries`, and persists the final state.

## Run it locally (no AWS, no Docker)

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt   # Windows
# source .venv/bin/activate && pip install -r requirements-dev.txt   # mac/Linux

cp .env.example .env   # already defaults to LOCAL_MODE=true

# terminal 1 – API
.venv/Scripts/python -m uvicorn app.main:app --reload

# terminal 2 – worker
.venv/Scripts/python -m worker.main
```

In `LOCAL_MODE=true`, both processes share an in-memory queue and store. **Important**: that means you need to run the API and worker in the *same* process to see end-to-end flow locally. The ready-to-use way to do that is via the test suite or `docker compose up`. For real cross-process flow, point both at AWS.

## Run with Docker

```bash
docker compose up --build
```

This starts the API on `:8000` and the worker as a separate container. (Both still default to `LOCAL_MODE=true` for the demo; for real cross-process flow set `LOCAL_MODE=false` and provide `SQS_QUEUE_URL` + `DYNAMODB_TABLE`.)

## Tests

```bash
.venv/Scripts/python -m pytest -q
```

Three layers:
- Pure handler tests (`test_job_processing.py`) – no I/O.
- API + worker tests against the in-memory queue/store – exercise the full submit → process → retry → fail flow.
- Real boto3 paths against [moto](https://github.com/getmoto/moto) – `test_sqs_dynamodb.py` proves the SQS and DynamoDB clients work without mocking the SDK itself.

19 tests, runs in under 15 seconds.

For the failure/retry testing notes, see [`docs/RELIABILITY_TEST_NOTES.md`](docs/RELIABILITY_TEST_NOTES.md).

## API examples

```bash
# submit
curl -X POST http://localhost:8000/jobs \
  -H 'Content-Type: application/json' \
  -d '{"type":"factorial","payload":{"n":10}}'
# -> {"id":"...","status":"pending","idempotent_replay":false}

# poll
curl http://localhost:8000/jobs/<id>
# -> {"id":"...","status":"completed","result":{"n":10,"factorial":3628800}, ...}

# idempotent submit
curl -X POST http://localhost:8000/jobs \
  -H 'Content-Type: application/json' \
  -d '{"type":"echo","payload":{"hi":1},"idempotency_key":"abc"}'
# repeating with the same idempotency_key returns the same id and idempotent_replay=true
```

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `LOCAL_MODE` | `true` | `true` = in-memory queue+store. `false` = SQS + DynamoDB. |
| `MAX_RETRIES` | `3` | Default retry budget per job. |
| `WORKER_POLL_INTERVAL_SECONDS` | `2` | Sleep between empty receives. |
| `WORKER_VISIBILITY_TIMEOUT_SECONDS` | `60` | SQS visibility timeout. |
| `AWS_REGION` | `us-west-2` | Region for SQS + DynamoDB. |
| `SQS_QUEUE_URL` | (unset) | Queue URL when `LOCAL_MODE=false`. |
| `DYNAMODB_TABLE` | `jobs` | Table name. |

When deployed on EC2 with an instance role, leave `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY` unset.

## Project layout

```
app/
  main.py              FastAPI producer
  config.py            pydantic-settings
  schemas.py           pydantic + enums
  job_processing.py    pure handler functions
  routers/
    health.py
    jobs.py
  queue/
    interface.py       QueueClient ABC
    inmemory.py        local fake
    sqs_client.py      boto3 SQS impl
  store/
    interface.py       JobStore ABC + JobRecord
    inmemory.py        local fake
    dynamodb_store.py  boto3 DynamoDB impl + table provisioner
worker/
  runner.py            poll loop with retry/idempotency logic
  main.py              `python -m worker.main` entry
tests/                 pytest, in-memory + moto
docs/                  architecture notes + reliability test notes
iam/                   per-service least-privilege policies
scripts/               run-api.sh, run-worker.sh, submit-job.sh
```

## Architecture (one paragraph)

API writes the new job to DynamoDB, sends a tiny `{"job_id": ...}` message to SQS, returns 202. Worker long-polls SQS, looks up the job in DynamoDB, runs the handler, writes the result back, deletes the message. On failure it increments `retry_count`, re-enqueues (or marks `failed` if it's hit `max_retries`), and lets SQS's dead-letter queue catch anything that loops forever. Both services log to CloudWatch and emit a few custom metrics (`JobsSubmitted`, `JobsCompleted`, `JobsFailedTerminal`, `JobLatencyMs`). Full diagram and ops playbook in [`docs/aws-architecture.md`](docs/aws-architecture.md).

## AWS pieces in the project

- **SQS** – producer/consumer with at-least-once delivery, visibility timeout, DLQ-ready.
- **DynamoDB** – partition-key design (UUID job ids), GSI for idempotency lookups, JSON payload columns.
- **IAM least privilege** – per-service policies (`iam/sqs-policy.json`, `iam/dynamodb-policy.json`, `iam/cloudwatch-policy.json`) scoped to one queue, one table, one log group prefix.
- **CloudWatch** – log groups + custom metrics namespace, alarm guidance.
- **Asynchronous processing** – API responds in ms; long jobs handled out of the request path.
- **Retry handling + idempotency** – capped retries, idempotency-key replay protection.
- **Worker services** – separate process with poll loop, signal handling, and graceful shutdown.
- **Distributed system basics** – clear interfaces between queue/store/worker so any one can be swapped (in-memory ↔ AWS).
- **Operational debugging** – health endpoint reports queue + store status; ops playbook in docs.

## Design decisions

- **Interfaces between worker, queue, and store.** `QueueClient` and `JobStore` are ABCs; in-memory and AWS impls both satisfy them. Lets the same worker code run in tests, locally, and against AWS without branching.
- **Worker logic in `Worker.run_once`.** Single-message processing is its own method, separate from the polling loop. That way unit tests don't have to mock signals or `time.sleep`.
- **Idempotency via GSI, not derived ids.** Job id and idempotency key are independent so you can replace one without rewriting the other.
- **Tiny SQS messages.** Only the job id rides on SQS; the payload stays in DynamoDB. Keeps us well under the 256 KB SQS message limit and avoids double-storing.
- **`pending` after a retry, not a separate `retrying` state.** Status enum stays small, and "pending in the queue" is exactly what the row is.

## Tradeoffs

- **No FIFO ordering.** Standard SQS reorders messages. For workloads that need strict ordering per-key (e.g., per-user ordering), this would need FIFO SQS with `MessageGroupId`.
- **Scan in `GET /jobs`.** Fine for hundreds or low thousands of jobs (the operator/debug case). Past that you'd want a GSI on `created_at` or move list-by-status to a separate path.
- **In-memory mode is single-process.** Means the local-mode demo isn't truly distributed across processes; it's a stand-in for "code runs without AWS credentials." Cross-process local dev is solved by pointing at LocalStack or moto's standalone server.
- **Worker concurrency is 1.** Each worker handles one message at a time. Horizontal scaling is "run more worker containers"; per-worker concurrency would need an executor pool, which adds complexity without a real load to justify it yet.

## What I learned

- The right abstraction layer for AWS code is a small interface plus two implementations, not a wrapper that tries to mirror every SDK call. Keeps the production code clean and the tests fast.
- moto worked better than hand-mocking boto3. The real boto3 client paths get exercised, so you catch errors like wrong key schemas or missing `IndexName` parameters that a hand-mock would silently let through.
- Idempotency is easy to write and easy to forget. Writing the test before the route saved me from a subtle bug where I was sending to SQS even on the replay path.
- Retry logic belongs in one function. I tried scattering it across the worker and the store; it became impossible to follow. One method, clear branches.
