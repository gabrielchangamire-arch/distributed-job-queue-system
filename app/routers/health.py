from fastapi import APIRouter

from app.config import get_settings
from app.queue import get_queue
from app.schemas import HealthOut
from app.store import get_store

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthOut)
def health() -> HealthOut:
    settings = get_settings()
    return HealthOut(
        status="ok",
        queue=get_queue().health(),
        store=get_store().health(),
        mode="local" if settings.local_mode else "aws",
    )
