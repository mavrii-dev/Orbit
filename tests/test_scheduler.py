"""Tests for the background scheduler."""

import pytest
import schedule as schedule_module

import Backend.scheduler as sched


class _StopLoop(Exception):
    """Raised to break out of the scheduler's infinite loop."""


@pytest.fixture(autouse=True)
def clean_schedule():
    """Keep the global schedule registry clean between tests."""
    schedule_module.clear()
    yield
    schedule_module.clear()


class TestStartScheduler:
    def test_schedule_time_changes_are_applied(self, monkeypatch):
        """A new schedule time must be picked up without a restart."""
        times = iter(["08:00", "09:00"])
        monkeypatch.setattr(sched, "load_config", lambda: {"schedule_time": next(times)})
        monkeypatch.setattr(sched, "run_digest", lambda: None)

        iterations = []

        def fake_sleep(_seconds):
            iterations.append(1)
            if len(iterations) >= 2:
                raise _StopLoop()

        monkeypatch.setattr(sched.time, "sleep", fake_sleep)

        with pytest.raises(_StopLoop):
            sched.start_scheduler()

        # The job was re-registered with the latest time, not duplicated.
        assert len(schedule_module.jobs) == 1
        assert schedule_module.jobs[0].at_time.strftime("%H:%M") == "09:00"

    def test_digest_is_scheduled_daily(self, monkeypatch):
        monkeypatch.setattr(sched, "load_config", lambda: {"schedule_time": "07:30"})
        monkeypatch.setattr(sched, "run_digest", lambda: None)

        def fake_sleep(_seconds):
            raise _StopLoop()

        monkeypatch.setattr(sched.time, "sleep", fake_sleep)

        with pytest.raises(_StopLoop):
            sched.start_scheduler()

        job = schedule_module.jobs[0]
        assert job.at_time.strftime("%H:%M") == "07:30"
        assert job.unit == "days"
