import os

os.environ.setdefault("LOCAL_MODE", "true")
os.environ.setdefault("APP_ENV", "test")

import pytest
from fastapi.testclient import TestClient

from app import queue as queue_pkg
from app import store as store_pkg
from app.config import get_settings
from app.main import app


@pytest.fixture(autouse=True)
def _reset_singletons():
    get_settings.cache_clear()
    queue_pkg.reset_queue_for_tests()
    store_pkg.reset_store_for_tests()
    yield
    queue_pkg.reset_queue_for_tests()
    store_pkg.reset_store_for_tests()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)
