"""Pure functions that do the actual work for a job type.

These are unit-testable on their own and the worker is just glue around them.
"""
from __future__ import annotations

import math
import time

from app.schemas import JobType


class JobExecutionError(Exception):
    pass


def _do_echo(payload: dict) -> dict:
    return {"echo": payload}


def _do_sleep(payload: dict) -> dict:
    seconds = float(payload.get("seconds", 0))
    if seconds < 0 or seconds > 30:
        raise JobExecutionError("sleep seconds must be in [0, 30]")
    time.sleep(seconds)
    return {"slept": seconds}


def _do_fail(payload: dict) -> dict:
    raise JobExecutionError(payload.get("reason", "deliberate failure"))


def _do_factorial(payload: dict) -> dict:
    n = payload.get("n")
    if not isinstance(n, int) or n < 0 or n > 500:
        raise JobExecutionError("n must be int in [0, 500]")
    return {"n": n, "factorial": math.factorial(n)}


_HANDLERS = {
    JobType.echo: _do_echo,
    JobType.sleep: _do_sleep,
    JobType.fail: _do_fail,
    JobType.factorial: _do_factorial,
}


def process(job_type: JobType, payload: dict) -> dict:
    handler = _HANDLERS.get(job_type)
    if handler is None:
        raise JobExecutionError(f"unknown job type: {job_type}")
    return handler(payload)
