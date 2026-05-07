from __future__ import annotations

import json

import boto3

from app.queue.interface import QueueClient, QueueMessage


class SQSQueue(QueueClient):
    def __init__(self, queue_url: str, region: str, visibility_timeout: int = 60) -> None:
        self.queue_url = queue_url
        self.visibility_timeout = visibility_timeout
        self._client = boto3.client("sqs", region_name=region)

    def health(self) -> str:
        try:
            self._client.get_queue_attributes(QueueUrl=self.queue_url, AttributeNames=["QueueArn"])
            return "ok"
        except Exception:
            return "down"

    def send(self, body: dict) -> None:
        self._client.send_message(QueueUrl=self.queue_url, MessageBody=json.dumps(body))

    def receive(self, max_messages: int = 1, wait_seconds: int = 0) -> list[QueueMessage]:
        # SQS allows up to 10 per receive call.
        max_messages = max(1, min(10, max_messages))
        res = self._client.receive_message(
            QueueUrl=self.queue_url,
            MaxNumberOfMessages=max_messages,
            WaitTimeSeconds=min(20, wait_seconds),
            VisibilityTimeout=self.visibility_timeout,
        )
        out: list[QueueMessage] = []
        for m in res.get("Messages", []):
            out.append(QueueMessage(body=json.loads(m["Body"]), receipt_handle=m["ReceiptHandle"]))
        return out

    def delete(self, receipt_handle: str) -> None:
        self._client.delete_message(QueueUrl=self.queue_url, ReceiptHandle=receipt_handle)
