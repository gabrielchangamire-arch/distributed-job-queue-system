from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class QueueMessage:
    body: dict
    receipt_handle: str  # opaque token used to delete the message after processing


class QueueClient(ABC):
    @abstractmethod
    def health(self) -> str: ...

    @abstractmethod
    def send(self, body: dict) -> None: ...

    @abstractmethod
    def receive(self, max_messages: int = 1, wait_seconds: int = 0) -> list[QueueMessage]: ...

    @abstractmethod
    def delete(self, receipt_handle: str) -> None: ...
