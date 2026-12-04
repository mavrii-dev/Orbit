"""Tests for the HTTP error helpers."""

from unittest.mock import MagicMock

from Backend.http_utils import describe_error, http_status, is_transient, unwrap_exception


class _Response:
    def __init__(self, status_code: int):
        self.status_code = status_code


def _error_with_status(status: int, message: str = "boom") -> Exception:
    error = Exception(message)
    error.status_code = status
    return error


class TestUnwrapException:
    def test_plain_exception_is_returned_unchanged(self):
        error = Exception("boom")
        assert unwrap_exception(error) is error

    def test_retry_error_is_unwrapped(self):
        """Tenacity hides the real cause behind a RetryError."""
        inner = ValueError("real cause")
        last_attempt = MagicMock()
        last_attempt.exception.return_value = inner

        error = Exception("RetryError[<Future ... raised HTTPError>]")
        error.last_attempt = last_attempt

        assert unwrap_exception(error) is inner
        assert describe_error(error) == "real cause"


class TestHttpStatus:
    def test_status_from_the_response(self):
        error = Exception("boom")
        error.response = _Response(403)
        assert http_status(error) == 403

    def test_status_from_the_exception(self):
        assert http_status(_error_with_status(500)) == 500

    def test_no_status(self):
        assert http_status(Exception("boom")) is None


class TestDescribeError:
    def test_the_message_is_a_single_line(self):
        assert describe_error(Exception("a\nb")) == "a b"

    def test_an_empty_message_falls_back_to_the_class_name(self):
        assert describe_error(Exception("")) == "Exception"

    def test_the_status_is_visible(self):
        assert "500" in describe_error(_error_with_status(500))

    def test_the_message_is_truncated(self):
        assert len(describe_error(Exception("x" * 500), limit=50)) == 50


class TestIsTransient:
    def test_client_errors_are_not_transient(self):
        for status in (400, 401, 403, 404):
            assert is_transient(_error_with_status(status)) is False

    def test_rate_limits_and_server_errors_are_transient(self):
        for status in (429, 500, 503):
            assert is_transient(_error_with_status(status)) is True

    def test_errors_without_a_status_are_transient(self):
        assert is_transient(Exception("timeout")) is True
