"""Tests for the GitHub repo activity fetcher."""

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from Backend.github_fetcher import fetch_repo_data


def _make_issue(title: str, url: str, is_pull_request: bool = False) -> MagicMock:
    """Build a mock PyGithub issue (or pull request) object."""
    issue = MagicMock()
    issue.title = title
    issue.state = "open"
    issue.html_url = url
    issue.created_at = datetime(2025, 1, 1, 9, 0, tzinfo=timezone.utc)
    issue.pull_request = MagicMock() if is_pull_request else None
    return issue


def _make_repo(issues: list, pulls: list) -> MagicMock:
    """Build a mock PyGithub repository object."""
    repo = MagicMock()
    repo.get_commits.return_value = []
    repo.get_issues.return_value = issues
    repo.get_pulls.return_value = pulls
    return repo


@pytest.fixture
def mock_github_client():
    """Patch the GitHub client and point the config at one fake repo."""
    repo = _make_repo([], [])

    client = MagicMock()
    client.get_repo.return_value = repo

    config = {
        "repos": [
            {
                "owner": "test",
                "name": "repo",
                "url": "https://github.com/test/repo",
                "description": "",
            }
        ]
    }

    with patch("Backend.github_fetcher._get_github_client", return_value=client), \
         patch("Backend.github_fetcher._check_rate_limit"), \
         patch("Backend.github_fetcher.load_config", return_value=config):
        yield client, repo


class TestGitHubClientCache:
    def test_client_is_cached_per_token(self, monkeypatch):
        """A token that changes after import must produce a new client."""
        from Backend.github_fetcher import (
            _get_github_client,
            clear_github_client_cache,
        )

        clear_github_client_cache()

        monkeypatch.setenv("GITHUB_TOKEN", "token-one")
        first = _get_github_client()

        monkeypatch.setenv("GITHUB_TOKEN", "token-two")
        second = _get_github_client()

        assert first is not second

    def test_same_token_reuses_the_client(self, monkeypatch):
        from Backend.github_fetcher import (
            _get_github_client,
            clear_github_client_cache,
        )

        clear_github_client_cache()
        monkeypatch.setenv("GITHUB_TOKEN", "token-one")

        assert _get_github_client() is _get_github_client()

    def test_missing_token_raises(self, monkeypatch):
        from Backend.github_fetcher import _get_github_client

        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
        with pytest.raises(ValueError):
            _get_github_client()


class TestFetchRepoData:
    def test_pull_requests_are_excluded_from_issues(self, mock_github_client):
        """GitHub returns PRs through the issues endpoint; they must not count twice."""
        client, repo = mock_github_client
        issue = _make_issue("Real issue", "https://github.com/test/repo/issues/1")
        pull_request = _make_issue(
            "A pull request",
            "https://github.com/test/repo/pull/2",
            is_pull_request=True,
        )
        repo.get_issues.return_value = [issue, pull_request]

        result = fetch_repo_data()

        assert len(result) == 1
        repo_data = result[0]
        assert [i["title"] for i in repo_data["issues"]] == ["Real issue"]
        assert repo_data["issues"][0]["url"] == "https://github.com/test/repo/issues/1"

    def test_issue_order_is_preserved(self, mock_github_client):
        client, repo = mock_github_client
        repo.get_issues.return_value = [
            _make_issue("First", "https://github.com/test/repo/issues/1"),
            _make_issue("Second", "https://github.com/test/repo/issues/2"),
            _make_issue("Third", "https://github.com/test/repo/issues/3"),
        ]

        result = fetch_repo_data()

        assert [i["title"] for i in result[0]["issues"]] == ["First", "Second", "Third"]

    def test_no_pull_requests_leaves_issues_untouched(self, mock_github_client):
        client, repo = mock_github_client
        repo.get_issues.return_value = [
            _make_issue("Only issue", "https://github.com/test/repo/issues/1"),
        ]

        result = fetch_repo_data()

        assert len(result[0]["issues"]) == 1
        assert result[0]["issues"][0]["title"] == "Only issue"
