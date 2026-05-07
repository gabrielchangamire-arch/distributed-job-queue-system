"""DynamoDB-backed job store.

Table design:
- Partition key: id (string, the job UUID)
- GSI: idempotency_key-index, partition key idempotency_key
- Items store the full job record as a JSON-serializable dict.

Why DynamoDB: jobs are accessed by id (point lookup) and listed only for ops
debugging. Single-partition reads scale horizontally and we don't need
relational queries.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json

import boto3
from boto3.dynamodb.conditions import Key

from app.schemas import JobStatus, JobType
from app.store.interface import JobRecord, JobStore, utcnow


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _parse_iso(s: str) -> datetime:
    return datetime.fromisoformat(s)


class DynamoDBJobStore(JobStore):
    IDEMPOTENCY_INDEX = "idempotency_key-index"

    def __init__(self, table_name: str, region: str) -> None:
        self.table_name = table_name
        self.region = region
        self._resource = boto3.resource("dynamodb", region_name=region)
        self._table = self._resource.Table(table_name)

    def health(self) -> str:
        try:
            self._resource.meta.client.describe_table(TableName=self.table_name)
            return "ok"
        except Exception:
            return "down"

    def _to_item(self, r: JobRecord) -> dict:
        return {
            "id": r.id,
            "type": r.type.value,
            "status": r.status.value,
            "payload": json.dumps(r.payload),
            "result": json.dumps(r.result) if r.result is not None else None,
            "error": r.error,
            "retry_count": r.retry_count,
            "max_retries": r.max_retries,
            "idempotency_key": r.idempotency_key,
            "created_at": _iso(r.created_at),
            "updated_at": _iso(r.updated_at),
        }

    def _from_item(self, item: dict) -> JobRecord:
        return JobRecord(
            id=item["id"],
            type=JobType(item["type"]),
            status=JobStatus(item["status"]),
            payload=json.loads(item["payload"]) if item.get("payload") else {},
            result=json.loads(item["result"]) if item.get("result") else None,
            error=item.get("error"),
            retry_count=int(item.get("retry_count", 0)),
            max_retries=int(item.get("max_retries", 3)),
            idempotency_key=item.get("idempotency_key"),
            created_at=_parse_iso(item["created_at"]),
            updated_at=_parse_iso(item["updated_at"]),
        )

    def create(self, record: JobRecord) -> None:
        self._table.put_item(Item={k: v for k, v in self._to_item(record).items() if v is not None})

    def get(self, job_id: str) -> JobRecord | None:
        res = self._table.get_item(Key={"id": job_id})
        item = res.get("Item")
        return self._from_item(item) if item else None

    def list(self, limit: int = 100) -> list[JobRecord]:
        # Scan is fine here: this is an ops/debug endpoint, not the hot path.
        res = self._table.scan(Limit=limit)
        return [self._from_item(i) for i in res.get("Items", [])]

    def find_by_idempotency_key(self, key: str) -> JobRecord | None:
        res = self._table.query(
            IndexName=self.IDEMPOTENCY_INDEX,
            KeyConditionExpression=Key("idempotency_key").eq(key),
            Limit=1,
        )
        items = res.get("Items", [])
        return self._from_item(items[0]) if items else None

    def update_status(
        self,
        job_id: str,
        *,
        status: JobStatus,
        result: dict | None = None,
        error: str | None = None,
        retry_count: int | None = None,
    ) -> JobRecord | None:
        existing = self.get(job_id)
        if existing is None:
            return None

        names: dict[str, str] = {"#s": "status", "#u": "updated_at"}
        values: dict[str, object] = {":s": status.value, ":u": _iso(utcnow())}
        sets = ["#s = :s", "#u = :u"]

        if result is not None:
            names["#r"] = "result"
            values[":r"] = json.dumps(result)
            sets.append("#r = :r")
        if error is not None:
            names["#e"] = "error"
            values[":e"] = error
            sets.append("#e = :e")
        if retry_count is not None:
            names["#rc"] = "retry_count"
            values[":rc"] = retry_count
            sets.append("#rc = :rc")

        self._table.update_item(
            Key={"id": job_id},
            UpdateExpression="SET " + ", ".join(sets),
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
        )
        return self.get(job_id)

    @staticmethod
    def create_table(table_name: str, region: str) -> None:
        """Helper for tests and one-off provisioning. In prod use IaC."""
        client = boto3.client("dynamodb", region_name=region)
        client.create_table(
            TableName=table_name,
            AttributeDefinitions=[
                {"AttributeName": "id", "AttributeType": "S"},
                {"AttributeName": "idempotency_key", "AttributeType": "S"},
            ],
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": DynamoDBJobStore.IDEMPOTENCY_INDEX,
                    "KeySchema": [{"AttributeName": "idempotency_key", "KeyType": "HASH"}],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        client.get_waiter("table_exists").wait(TableName=table_name)
