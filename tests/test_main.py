"""Tests for the entry point."""

import logging

import pytest

import main as orbit_main


class TestCheckEnvKeys:
    def _set_env(self, monkeypatch, provider, keys):
        for key in ("GITHUB_TOKEN", "GROQ_API_KEY", "OPENAI_API_KEY",
                    "ANTHROPIC_API_KEY", "GMAIL_USER", "GMAIL_APP_PASSWORD"):
            monkeypatch.delenv(key, raising=False)
        for key, value in keys.items():
            monkeypatch.setenv(key, value)

    def test_missing_keys_are_reported(self, monkeypatch, tmp_path):
        import Backend.config as cfg
        monkeypatch.setattr(cfg, "CONFIG_PATH", str(tmp_path / "config.json"))
        self._set_env(monkeypatch, "groq", {})

        assert orbit_main._check_env_keys() is False

    def test_all_required_keys_present(self, monkeypatch, tmp_path):
        import Backend.config as cfg
        monkeypatch.setattr(cfg, "CONFIG_PATH", str(tmp_path / "config.json"))
        self._set_env(monkeypatch, "groq", {
            "GITHUB_TOKEN": "t",
            "GROQ_API_KEY": "k",
            "GMAIL_USER": "u",
            "GMAIL_APP_PASSWORD": "p",
        })

        assert orbit_main._check_env_keys() is True

    def test_openai_user_does_not_need_a_groq_key(self, monkeypatch, tmp_path):
        import Backend.config as cfg
        path = str(tmp_path / "config.json")
        monkeypatch.setattr(cfg, "CONFIG_PATH", path)
        cfg.save_config({**cfg.DEFAULT_CONFIG, "llm_provider": "openai"})
        self._set_env(monkeypatch, "openai", {
            "GITHUB_TOKEN": "t",
            "OPENAI_API_KEY": "k",
            "GMAIL_USER": "u",
            "GMAIL_APP_PASSWORD": "p",
        })

        assert orbit_main._check_env_keys() is True

    def test_ollama_user_does_not_need_any_api_key(self, monkeypatch, tmp_path):
        import Backend.config as cfg
        path = str(tmp_path / "config.json")
        monkeypatch.setattr(cfg, "CONFIG_PATH", path)
        cfg.save_config({**cfg.DEFAULT_CONFIG, "llm_provider": "ollama"})
        self._set_env(monkeypatch, "ollama", {
            "GITHUB_TOKEN": "t",
            "GMAIL_USER": "u",
            "GMAIL_APP_PASSWORD": "p",
        })

        assert orbit_main._check_env_keys() is True


class TestFileLogging:
    def test_log_file_is_written(self, monkeypatch, tmp_path):
        log_dir = tmp_path / "logs"
        log_file = log_dir / "orbit.log"
        monkeypatch.setattr(orbit_main, "LOG_DIR", str(log_dir))
        monkeypatch.setattr(orbit_main, "LOG_FILE", str(log_file))

        root = logging.getLogger()
        before = list(root.handlers)
        try:
            orbit_main._setup_file_logging()
            logging.getLogger("orbit").warning("a warning from the test")
            for handler in root.handlers:
                handler.flush()

            assert log_file.exists()
            assert "a warning from the test" in log_file.read_text()
        finally:
            for handler in list(root.handlers):
                if handler not in before:
                    root.removeHandler(handler)
                    handler.close()
