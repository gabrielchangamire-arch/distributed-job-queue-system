# AWS Architecture

## Diagram

```mermaid
flowchart LR
    Client[Client]
    API[FastAPI Producer<br/>EC2 / ECS]
    SQS[(Amazon SQS<br/>jobs-queue)]
    DLQ[(SQS Dead Letter Queue<br/>jobs-dlq)]
    Worker[Worker Process<br/>EC2 / ECS]
    DDB[(DynamoDB<br/>jobs table)]
    CW[CloudWatch Logs + Metrics]

    Client -- "POST /jobs" --> API
    Client -- "GET /jobs/{id}" --> API
    API -- "PutItem" --> DDB
    API -- "SendMessage" --> SQS
    SQS -- "ReceiveMessage" --> Worker
    SQS -- "after maxReceiveCount" --> DLQ
    Worker -- "GetItem / UpdateItem" --> DDB
    Worker -- "DeleteMessage" --> SQS
    API -. logs .-> CW
    Worker -. logs .-> CW
```

## Why this shape

**Producer / consumer split.** The API responds in milliseconds because all it does is write to DynamoDB and enqueue. Long-running work happens out of the request path, which makes the API safe to scale independently and easy to keep behind a load balancer with short timeouts.

**SQS for the queue.** Standard SQS gives at-least-once delivery, automatic retry on visibility timeout expiry, and a dead-letter queue when a message fails too many times. We don't need FIFO ordering for this workload, so standard SQS is cheaper and higher throughput.

**DynamoDB for job state.** Jobs are looked up by id (point reads) and occasionally by idempotency key (GSI). Both are O(1) on DynamoDB. We don't need joins or transactions across many rows. PAY_PER_REQUEST billing makes the cost predictable for a low/spiky job rate.

**One log group per service in CloudWatch.** `/jobs/api` and `/jobs/worker`. Metrics emit to the `JobsService` namespace.

## DynamoDB table layout

| Attribute | Type | Purpose |
|---|---|---|
| `id` | string (PK) | Job UUID. Point lookup. |
| `type` | string | `echo`, `sleep`, `fail`, `factorial`. |
| `status` | string | `pending` / `in_progress` / `completed` / `failed`. |
| `payload` | string (JSON) | Inputs to the handler. |
| `result` | string (JSON) | Output on success. |
| `error` | string | Last error message. |
| `retry_count` | number | Attempts so far. |
| `max_retries` | number | Stops retrying after this. |
| `idempotency_key` | string (GSI PK) | Optional caller key for replay-safe submission. |
| `created_at` / `updated_at` | string (ISO-8601) | Audit. |

GSI `idempotency_key-index` keys on `idempotency_key`. Used by the producer to detect duplicate submits.

**Why `id` as the partition key.** Job IDs are random UUIDs, which spreads writes evenly across partitions. There's no hot key.

## SQS message format

```json
{ "job_id": "9f1e..." }
```

Just the id. The full payload lives in DynamoDB so SQS messages stay tiny (well under the 256 KB limit) and we don't double-store the payload.

## Retry handling

1. Worker pulls a message, marks the job `in_progress`.
2. On handler success: store `completed` + result, delete the message.
3. On handler failure:
   - `retry_count + 1 <= max_retries`: store back to `pending`, increment `retry_count`, re-enqueue, delete the original message.
   - else: store `failed` (terminal), delete the message.
4. If the worker crashes mid-processing, the message reappears after `VisibilityTimeout`. SQS's `maxReceiveCount` on the source queue routes chronic failures to the DLQ.

This is at-least-once. Handlers must be safe to run more than once (idempotent).

## Idempotency

Producer-side: caller supplies `idempotency_key`. The API queries the GSI; if a record exists, it returns the existing job id and `idempotent_replay: true`. No new SQS message, no new DynamoDB row.

Why GSI and not a conditional `PutItem`: a conditional put on the primary key would require us to derive `id` from the idempotency key, which leaks the key into the id and makes it harder to rotate. GSI keeps the two concerns separated.

## CloudWatch

Log groups:

- `/jobs/api`
- `/jobs/worker`

Metrics under namespace `JobsService`:

- `JobsSubmitted` (count, dimension: `type`)
- `JobsCompleted` (count, dimension: `type`)
- `JobsFailedTerminal` (count)
- `JobLatencyMs` (timer, completed - created)

Hook these up to alarms: page on `JobsFailedTerminal > 0` over 5 minutes, or `JobLatencyMs.p99 > 60s`.

## Operational debugging playbook

| Symptom | Where to look |
|---|---|
| Jobs stuck in `pending` | SQS queue depth (`ApproximateNumberOfMessagesVisible`); is the worker running? |
| Jobs stuck in `in_progress` | Worker crashed mid-job. Wait `VisibilityTimeout`, message will reappear. |
| Same job repeated | Idempotency key missing or different. Check producer logs. |
| All jobs failing | Recent deploy? Check `error` field on the latest jobs in DynamoDB. |
| Cost spike | DynamoDB consumed capacity, SQS request count, or CloudWatch logs ingestion. |
