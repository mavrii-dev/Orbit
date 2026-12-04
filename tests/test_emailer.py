"""Tests for emailer module."""

from unittest.mock import MagicMock, patch

import requests

from Backend.emailer import (
    DISCORD_EMBED_LIMIT,
    _markdown_to_html,
    _split_for_discord,
    send_digest,
    send_digest_discord,
    send_digest_email,
    send_digest_slack,
)


class TestMarkdownToHtml:
    def test_headers(self):
        result = _markdown_to_html("# Hello")
        assert "<h1" in result
        assert "Hello" in result

    def test_bold(self):
        result = _markdown_to_html("**bold text**")
        assert "<strong" in result
        assert "bold text" in result

    def test_links(self):
        result = _markdown_to_html("[click](https://example.com)")
        assert "https://example.com" in result
        assert "click" in result


class TestSendDigestEmail:
    def test_missing_credentials_returns_false(self, monkeypatch):
        monkeypatch.delenv("GMAIL_USER", raising=False)
        monkeypatch.delenv("GMAIL_APP_PASSWORD", raising=False)
        result = send_digest_email("test@test.com", "Hello")
        assert result is False

    def test_send_success(self, monkeypatch):
        monkeypatch.setenv("GMAIL_USER", "test@gmail.com")
        monkeypatch.setenv("GMAIL_APP_PASSWORD", "password")

        with patch("Backend.emailer.smtplib.SMTP_SSL") as mock_smtp:
            mock_server = MagicMock()
            mock_smtp.return_value.__enter__ = MagicMock(return_value=mock_server)
            mock_smtp.return_value.__exit__ = MagicMock(return_value=False)

            result = send_digest_email("test@test.com", "Hello digest")
            assert result is True
            mock_server.login.assert_called_once()
            mock_server.sendmail.assert_called_once()

    def test_credentials_are_read_at_call_time(self, monkeypatch):
        """Credentials set after import (e.g. by the wizard) must be picked up."""
        monkeypatch.delenv("GMAIL_USER", raising=False)
        monkeypatch.delenv("GMAIL_APP_PASSWORD", raising=False)

        with patch("Backend.emailer.smtplib.SMTP_SSL") as mock_smtp:
            mock_server = MagicMock()
            mock_smtp.return_value.__enter__ = MagicMock(return_value=mock_server)
            mock_smtp.return_value.__exit__ = MagicMock(return_value=False)

            assert send_digest_email("test@test.com", "Hello") is False

            # The wizard writes .env after this module was imported.
            monkeypatch.setenv("GMAIL_USER", "later@gmail.com")
            monkeypatch.setenv("GMAIL_APP_PASSWORD", "later-password")

            assert send_digest_email("test@test.com", "Hello") is True
            mock_server.login.assert_called_once_with("later@gmail.com", "later-password")


class TestSplitForDiscord:
    def test_short_text_is_one_chunk(self):
        assert _split_for_discord("hello") == ["hello"]

    def test_long_text_is_split_on_newline_boundary(self):
        text = "\n".join(f"line {i}" for i in range(1000))
        chunks = _split_for_discord(text)
        assert len(chunks) > 1
        assert all(len(c) <= DISCORD_EMBED_LIMIT for c in chunks)
        assert "\n".join(chunks) == text

    def test_text_without_newlines_is_split(self):
        text = "x" * (DISCORD_EMBED_LIMIT * 2 + 10)
        chunks = _split_for_discord(text)
        assert len(chunks) == 3
        assert all(len(c) <= DISCORD_EMBED_LIMIT for c in chunks)
        assert "".join(chunks) == text


class TestSendDigestSlack:
    def _enable_slack(self, tmp_config_dir):
        import Backend.config as cfg
        cfg_data = cfg.load_config()
        cfg_data["slack_webhook_url"] = "https://hooks.slack.com/services/test"
        cfg.save_config(cfg_data)

    def test_missing_webhook_returns_false(self, tmp_config_dir, monkeypatch):
        monkeypatch.delenv("SLACK_WEBHOOK_URL", raising=False)
        assert send_digest_slack("digest") is False

    def test_env_webhook_is_used_when_config_is_empty(self, tmp_config_dir, monkeypatch):
        monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/from-env")
        urls = []

        def fake_post(url, json=None, timeout=None):
            urls.append(url)
            response = MagicMock()
            response.raise_for_status = MagicMock()
            return response

        monkeypatch.setattr(requests, "post", fake_post)

        assert send_digest_slack("digest") is True
        assert urls == ["https://hooks.slack.com/services/from-env"]

    def test_config_webhook_wins_over_env(self, tmp_config_dir, monkeypatch):
        self._enable_slack(tmp_config_dir)
        monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/from-env")
        urls = []

        def fake_post(url, json=None, timeout=None):
            urls.append(url)
            response = MagicMock()
            response.raise_for_status = MagicMock()
            return response

        monkeypatch.setattr(requests, "post", fake_post)

        assert send_digest_slack("digest") is True
        assert urls == ["https://hooks.slack.com/services/test"]


class TestSendDigestDiscord:
    def _enable_discord(self, tmp_config_dir):
        import Backend.config as cfg
        cfg_data = cfg.load_config()
        cfg_data["discord_webhook_url"] = "https://discord.com/api/webhooks/test"
        cfg.save_config(cfg_data)

    def _capture_posts(self, monkeypatch):
        posts = []

        def fake_post(url, json=None, timeout=None):
            posts.append(json)
            response = MagicMock()
            response.raise_for_status = MagicMock()
            return response

        monkeypatch.setattr(requests, "post", fake_post)
        return posts

    def test_short_digest_is_one_post(self, tmp_config_dir, monkeypatch):
        self._enable_discord(tmp_config_dir)
        posts = self._capture_posts(monkeypatch)

        assert send_digest_discord("short digest") is True
        assert len(posts) == 1
        assert posts[0]["embeds"][0]["description"] == "short digest"

    def test_long_digest_is_sent_in_multiple_posts(self, tmp_config_dir, monkeypatch):
        self._enable_discord(tmp_config_dir)
        posts = self._capture_posts(monkeypatch)

        long_text = "\n".join(f"line {i}" for i in range(2000))

        assert send_digest_discord(long_text) is True
        assert len(posts) > 1
        for payload in posts:
            description = payload["embeds"][0]["description"]
            assert len(description) <= DISCORD_EMBED_LIMIT
        # Nothing is dropped.
        joined = "\n".join(p["embeds"][0]["description"] for p in posts)
        assert joined == long_text

    def test_missing_webhook_returns_false(self, tmp_config_dir, monkeypatch):
        monkeypatch.delenv("DISCORD_WEBHOOK_URL", raising=False)
        assert send_digest_discord("digest") is False

    def test_env_webhook_is_used_when_config_is_empty(self, tmp_config_dir, monkeypatch):
        """A .env-only setup must work without the GUI having saved a URL."""
        monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.com/api/webhooks/from-env")
        posts = self._capture_posts(monkeypatch)

        assert send_digest_discord("digest") is True
        assert len(posts) == 1

    def test_config_webhook_wins_over_env(self, tmp_config_dir, monkeypatch):
        self._enable_discord(tmp_config_dir)
        monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.com/api/webhooks/from-env")

        urls = []

        def fake_post(url, json=None, timeout=None):
            urls.append(url)
            response = MagicMock()
            response.raise_for_status = MagicMock()
            return response

        monkeypatch.setattr(requests, "post", fake_post)

        assert send_digest_discord("digest") is True
        assert urls == ["https://discord.com/api/webhooks/test"]


class TestSendDigest:
    def test_email_channel_only(self, tmp_config_dir):
        with patch("Backend.emailer.send_digest_email", return_value=True) as mock_email:
            result = send_digest("test@test.com", "Hello")
            assert result["email"] is True
            mock_email.assert_called_once()

    def test_slack_channel(self, tmp_config_dir):
        with patch("Backend.emailer.send_digest_email", return_value=True), \
             patch("Backend.emailer.send_digest_slack", return_value=True) as mock_slack:

            # Update config to include slack
            import Backend.config as cfg
            cfg_data = cfg.load_config()
            cfg_data["notification_channels"] = ["email", "slack"]
            cfg.save_config(cfg_data)

            result = send_digest("test@test.com", "Hello")
            assert result["email"] is True
            assert result["slack"] is True
            mock_slack.assert_called_once()
