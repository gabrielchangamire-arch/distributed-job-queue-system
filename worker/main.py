"""Entry point for the worker process: `python -m worker.main`."""
from app.config import get_settings
from app.logging_config import configure_logging
from worker.runner import Worker


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    Worker().run_forever()


if __name__ == "__main__":
    main()
