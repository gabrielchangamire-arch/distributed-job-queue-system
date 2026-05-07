import pytest

from app.job_processing import JobExecutionError, process
from app.schemas import JobType


def test_echo_returns_payload():
    assert process(JobType.echo, {"a": 1}) == {"echo": {"a": 1}}


def test_factorial_ok():
    assert process(JobType.factorial, {"n": 5}) == {"n": 5, "factorial": 120}


def test_factorial_invalid():
    with pytest.raises(JobExecutionError):
        process(JobType.factorial, {"n": -1})
    with pytest.raises(JobExecutionError):
        process(JobType.factorial, {"n": "abc"})


def test_fail_raises():
    with pytest.raises(JobExecutionError):
        process(JobType.fail, {"reason": "boom"})


def test_sleep_bounded():
    assert process(JobType.sleep, {"seconds": 0}) == {"slept": 0.0}
    with pytest.raises(JobExecutionError):
        process(JobType.sleep, {"seconds": 31})
