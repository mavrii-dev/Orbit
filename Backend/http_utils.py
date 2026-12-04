"""Helpers for describing HTTP failures.

Tenacity wraps the original failure in a ``RetryError`` whose ``str()`` is
useless when debugging::

    RetryError[<Future at 0x7f2dac2276a0 state=finished raised HTTPError>]

The helpers here dig out the original exception so the logs show the actual
HTTP status instead of an opaque wrapper.
"""

import logging

logger = logging.getLogger(__name__)


def unwrap_exception(exc: BaseException) -> BaseException:
    """Return the original exception behind a tenacity RetryError.

    Exceptions that are not retry wrappers are returned unchanged.
    """
    last_attempt = getattr(exc, "last_attempt", None)
    if last_attempt is not None:
        cause = last_attempt.exception()
        if cause is not None:
            return cause
    return exc


def http_status(exc: BaseException) -> int | None:
    """Return the HTTP status code carried by an exception, if any."""
    root = unwrap_exception(exc)

    response = getattr(root, "response", None)
    if response is not None:
        status = getattr(response, "status_code", None)
        if isinstance(status, int):
            return status

    status = getattr(root, "status_code", None)
    if isinstance(status, int):
        return status

    return None


def describe_error(exc: BaseException, limit: int = 200) -> str:
    """Summarise an exception as a single short line, including the status."""
    root = unwrap_exception(exc)

    message = " ".join(str(root).split())
    if not message:
        message = root.__class__.__name__

    status = http_status(root)
    if status is not None and f"{status}" not in message:
        message = f"HTTP {status}: {message}"

    return message[:limit]


def is_transient(exc: BaseException) -> bool:
    """True when a failed request is worth retrying.

    Client errors are not transient: a 403 stays a 403 and a 404 stays a 404,
    so retrying only wastes time. Rate limits (429) and server errors (5xx)
    are worth another attempt, as are failures without a status code
    (timeouts, connection resets).
    """
    status = http_status(exc)
    if status is None:
        return True
    return status == 429 or status >= 500
