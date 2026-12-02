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


class TestRunDigest:
    def _patch_dependencies(self, monkeypatch, send_results):
        saved = []
        monkeypatch.setattr(sched, "load_config", lambda: {
            "email": "me@example.com",
            "source_states": {"hf": False, "reddit": False, "devto": False, "trending": False},
        })
        monkeypatch.setattr(sched, "fetch_repo_data", lambda: [])
        monkeypatch.setattr(sched, "generate_digest", lambda **kwargs: "DIGEST TEXT")
        monkeypatch.setattr(sched, "send_digest", lambda email, digest: send_results)
        monkeypatch.setattr(sched, "save_to_history", lambda digest: saved.append(digest))
        return saved

    def test_successful_send_is_saved_to_history(self, monkeypatch):
        saved = self._patch_dependencies(monkeypatch, {"email": True})

        results = sched.run_digest()

        assert results == {"email": True}
        assert saved == ["DIGEST TEXT"]

    def test_saved_once_when_multiple_channels_succeed(self, monkeypatch):
        saved = self._patch_dependencies(monkeypatch, {"email": True, "slack": True})

        sched.run_digest()

        assert saved == ["DIGEST TEXT"]

    def test_failed_send_is_not_saved_to_history(self, monkeypatch):
        saved = self._patch_dependencies(monkeypatch, {"email": False})

        results = sched.run_digest()

        assert results == {"email": False}
        assert saved == []

    def test_no_email_returns_none(self, monkeypatch):
        monkeypatch.setattr(sched, "load_config", lambda: {"email": ""})

        assert sched.run_digest() is None
