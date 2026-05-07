from app.config import get_settings
from app.store.interface import JobStore
from app.store.inmemory import InMemoryJobStore
from app.store.dynamodb_store import DynamoDBJobStore

_store: JobStore | None = None


def get_store() -> JobStore:
    global _store
    if _store is None:
        settings = get_settings()
        if settings.local_mode:
            _store = InMemoryJobStore()
        else:
            _store = DynamoDBJobStore(table_name=settings.dynamodb_table, region=settings.aws_region)
    return _store


def reset_store_for_tests() -> None:
    global _store
    _store = None
