"""Tests for digest generator."""

from unittest.mock import patch

from Backend.digest_generator import generate_digest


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

    def test_llm_failure_returns_error_message(self, sample_github_repo_data):
        with patch("Backend.digest_generator._call_llm") as mock_llm:
            mock_llm.side_effect = Exception("API down")
            result = generate_digest(digest_data=sample_github_repo_data)
            assert "Digest generation failed" in result
            assert "API down" in result
            assert "Raw data has been logged." in result
            # The raw source data must not leak into the digest.
            assert "test/repo" not in result
            assert "Fix bug" not in result
            assert "GITHUB REPO ACTIVITY" not in result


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
