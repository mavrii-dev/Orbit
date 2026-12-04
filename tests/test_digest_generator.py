"""Tests for digest generator."""

from unittest.mock import patch

import pytest

from Backend.digest_generator import DigestGenerationError, generate_digest


class TestGenerateDigest:
    def test_empty_data_returns_fallback(self):
        result = generate_digest()
        assert result == "No activity found in the last 24 hours."

    def test_empty_raw_returns_fallback(self):
        result = generate_digest(raw="")
        assert result == "No activity found in the last 24 hours."

    def test_raw_payload_is_passed_to_the_llm(self):
        with patch("Backend.digest_generator._call_llm") as mock_llm:
            mock_llm.return_value = "Mock digest output"
            result = generate_digest(raw="=== CUSTOM SECTION ===\n- an item")
            assert result == "Mock digest output"
            prompt = mock_llm.call_args[0][0]
            assert "=== CUSTOM SECTION ===" in prompt
            assert "- an item" in prompt

    def test_github_data_formats_correctly(self, sample_github_repo_data):
        with patch("Backend.digest_generator._call_llm") as mock_llm:
            mock_llm.return_value = "Mock digest output"
            result = generate_digest(digest_data=sample_github_repo_data)
            assert result == "Mock digest output"
            # Verify the prompt contains repo data
            call_args = mock_llm.call_args[0][0]
            assert "test/repo" in call_args
            assert "Fix bug" in call_args

    def test_hf_data_formats_correctly(self):
        hf = {"papers": [{"title": "Test Paper", "url": "https://huggingface.co/papers/123"}], "models": []}
        with patch("Backend.digest_generator._call_llm") as mock_llm:
            mock_llm.return_value = "Mock digest"
            result = generate_digest(hf_data=hf)
            assert result == "Mock digest"
            assert "Test Paper" in mock_llm.call_args[0][0]

    def test_llm_failure_raises_an_error(self, sample_github_repo_data):
        """A failed generation must not be turned into a digest."""
        with patch("Backend.digest_generator._call_llm") as mock_llm:
            mock_llm.side_effect = Exception("API down")
            with pytest.raises(DigestGenerationError) as excinfo:
                generate_digest(digest_data=sample_github_repo_data)

            assert "API down" in str(excinfo.value)
            # The raw source data must not leak into the error message.
            assert "test/repo" not in str(excinfo.value)
            assert "Fix bug" not in str(excinfo.value)
            assert "GITHUB REPO ACTIVITY" not in str(excinfo.value)

    def test_llm_failure_does_not_return_a_digest(self, sample_github_repo_data):
        with patch("Backend.digest_generator._call_llm") as mock_llm:
            mock_llm.side_effect = Exception("API down")
            with pytest.raises(DigestGenerationError):
                generate_digest(digest_data=sample_github_repo_data)


class TestMissingModelFallback:
    """A model the provider dropped must not break every future digest."""

    def test_model_not_found_is_detected(self):
        from Backend.digest_generator import _is_model_missing
        from Backend.http_utils import http_status

        class _Response:
            status_code = 404

        error = Exception("boom")
        error.response = _Response()
        assert _is_model_missing(error) is True
        assert http_status(error) == 404

    def test_model_not_found_is_detected_from_the_message(self):
        from Backend.digest_generator import _is_model_missing

        error = Exception("The model `old-model` does not exist or you do not have access to it.")
        assert _is_model_missing(error) is True

    def test_other_errors_are_not_model_errors(self):
        from Backend.digest_generator import _is_model_missing

        assert _is_model_missing(Exception("rate limit reached")) is False

    def test_a_missing_model_is_replaced(self, tmp_config_dir):
        """The digest is generated with a model the provider still serves."""
        from Backend import digest_generator

        calls = []

        def fake_call_llm(prompt, temperature=0.5):
            calls.append(prompt)
            if len(calls) == 1:
                raise Exception(
                    "The model `gone-model` does not exist or you do not have access to it."
                )
            return "Mock digest output"

        with patch.object(digest_generator, "_call_llm", side_effect=fake_call_llm):
            with patch.object(
                digest_generator,
                "_pick_replacement_model",
                return_value="openai/gpt-oss-120b",
            ):
                result = generate_digest(raw="=== SECTION ===\n- an item")

        assert result == "Mock digest output"
        assert len(calls) == 2

    def test_the_replacement_model_is_saved(self, tmp_config_dir):
        from Backend import digest_generator
        from Backend.config import load_config

        with patch.object(
            digest_generator, "_pick_replacement_model", return_value="openai/gpt-oss-120b"
        ):
            digest_generator._switch_model("openai/gpt-oss-120b")

        assert load_config()["llm_model"] == "openai/gpt-oss-120b"


class TestFormatSourceData:
    def test_formats_every_source_through_the_plugins(self, sample_github_repo_data):
        from Backend.digest_generator import format_source_data

        raw = format_source_data(
            digest_data=sample_github_repo_data,
            hf_data={"papers": [{"title": "Paper", "url": "u"}], "models": []},
            reddit_data=[{"subreddit": "r", "title": "T", "upvotes": 1, "url": "u"}],
            devto_data=[{"tag": "py", "title": "A", "author": "B", "reactions": 2, "url": "u"}],
            gh_trending=[{"name": "n", "stars": "9", "description": "d", "url": "u"}],
        )

        assert "=== GITHUB REPO ACTIVITY ===" in raw
        assert "=== HUGGINGFACE TRENDING ===" in raw
        assert "=== REDDIT HOT POSTS ===" in raw
        assert "=== DEV.TO ARTICLES ===" in raw
        assert "=== GITHUB TRENDING ===" in raw

    def test_empty_sources_give_empty_text(self):
        from Backend.digest_generator import format_source_data

        assert format_source_data() == ""


class TestCallLlm:
    def test_retry_is_configured(self):
        """Transient provider failures must be retried."""
        from Backend.digest_generator import _call_llm

        assert hasattr(_call_llm, "retry")
        assert _call_llm.retry.stop.max_attempt_number == 3

    def test_short_error_is_single_line(self):
        from Backend.digest_generator import _short_error

        assert _short_error(Exception("boom")) == "boom"
        assert _short_error(Exception("a\nb")) == "a b"
        assert _short_error(Exception("")) == "Exception"
