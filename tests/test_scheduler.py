"""Tests for the background scheduler."""

from unittest.mock import MagicMock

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


class TestOrchestrateFetch:
    def _fake_plugin(self, key, data=None, formatted=None, error=None):
        plugin = MagicMock()
        plugin.key = key
        plugin.fetch = MagicMock(side_effect=error) if error else MagicMock(return_value=data)
        plugin.format_raw = MagicMock(return_value=formatted if formatted is not None else "")
        return plugin

    def test_enabled_sources_are_fetched_and_formatted(self, monkeypatch):
        import Backend.sources as sources

        plugin_a = self._fake_plugin("alpha", data=["a"], formatted="SECTION A")
        plugin_b = self._fake_plugin("beta", data=["b"], formatted="SECTION B")
        monkeypatch.setattr(sources, "SOURCES", {"alpha": plugin_a, "beta": plugin_b})

        fetch_results, source_status = sched.orchestrate_fetch({"alpha": True, "beta": True})

        assert fetch_results == {"alpha": "SECTION A", "beta": "SECTION B"}
        assert source_status == {"alpha": "ok", "beta": "ok"}
        plugin_a.fetch.assert_called_once()
        plugin_b.fetch.assert_called_once()
        plugin_a.format_raw.assert_called_once_with(["a"])

    def test_disabled_sources_are_skipped(self, monkeypatch):
        import Backend.sources as sources

        plugin_a = self._fake_plugin("alpha", data=["a"], formatted="SECTION A")
        plugin_b = self._fake_plugin("beta", data=["b"], formatted="SECTION B")
        monkeypatch.setattr(sources, "SOURCES", {"alpha": plugin_a, "beta": plugin_b})

        fetch_results, source_status = sched.orchestrate_fetch({"alpha": True, "beta": False})

        assert fetch_results == {"alpha": "SECTION A"}
        assert source_status == {"alpha": "ok"}
        plugin_b.fetch.assert_not_called()

    def test_failing_source_does_not_stop_the_others(self, monkeypatch):
        import Backend.sources as sources

        plugin_ok = self._fake_plugin("alpha", data=["a"], formatted="SECTION A")
        plugin_bad = self._fake_plugin("beta", error=RuntimeError("boom"))
        monkeypatch.setattr(sources, "SOURCES", {"alpha": plugin_ok, "beta": plugin_bad})

        fetch_results, source_status = sched.orchestrate_fetch({"alpha": True, "beta": True})

        assert fetch_results["alpha"] == "SECTION A"
        assert fetch_results["beta"] == ""
        assert source_status["alpha"] == "ok"
        assert source_status["beta"].startswith("error: ")

    def test_results_follow_the_source_order(self, monkeypatch):
        import Backend.sources as sources

        monkeypatch.setattr(sources, "SOURCES", {
            "alpha": self._fake_plugin("alpha", data=[], formatted="SECTION A"),
            "beta": self._fake_plugin("beta", data=[], formatted="SECTION B"),
        })

        fetch_results, _ = sched.orchestrate_fetch({"alpha": True, "beta": True})

        assert list(fetch_results.keys()) == ["alpha", "beta"]


class TestBuildRawText:
    def test_sections_are_joined(self):
        assert sched.build_raw_text({"a": "SECTION A", "b": "SECTION B"}) == "SECTION A\nSECTION B"

    def test_empty_sections_are_dropped(self):
        assert sched.build_raw_text({"a": "SECTION A", "b": "", "c": "   "}) == "SECTION A"

    def test_no_sections_gives_empty_text(self):
        assert sched.build_raw_text({}) == ""


class TestRunDigest:
    def _patch_dependencies(self, monkeypatch, send_results):
        saved = []
        monkeypatch.setattr(sched, "load_config", lambda: {
            "email": "me@example.com",
            "source_states": {"hf": False, "reddit": False, "devto": False, "trending": False},
        })
        monkeypatch.setattr(
            sched,
            "orchestrate_fetch",
            lambda states: ({"github": "GITHUB SECTION"}, {"github": "ok"}),
        )
        monkeypatch.setattr(sched, "generate_digest", lambda raw=None: "DIGEST TEXT")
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

    def test_generation_failure_sends_nothing(self, monkeypatch):
        """A failed generation must not be sent or saved."""
        from Backend.digest_generator import DigestGenerationError

        sent = []
        saved = []
        monkeypatch.setattr(sched, "load_config", lambda: {
            "email": "me@example.com",
            "source_states": {"hf": False, "reddit": False, "devto": False, "trending": False},
        })
        monkeypatch.setattr(
            sched,
            "orchestrate_fetch",
            lambda states: ({"github": "GITHUB SECTION"}, {"github": "ok"}),
        )

        def boom(raw=None):
            raise DigestGenerationError("Digest generation failed: HTTP 404: model gone")

        monkeypatch.setattr(sched, "generate_digest", boom)
        monkeypatch.setattr(sched, "send_digest", lambda email, digest: sent.append(digest))
        monkeypatch.setattr(sched, "save_to_history", lambda digest: saved.append(digest))

        assert sched.run_digest() is None
        assert sent == []
        assert saved == []
