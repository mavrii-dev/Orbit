"""Tests for Reddit fetcher."""

import responses

from Backend.reddit_fetcher import fetch_reddit_data


class TestFetchRedditData:
    @responses.activate
    def test_fetch_success(self, sample_reddit_data):
        responses.add(
            responses.GET,
            "https://www.reddit.com/r/MachineLearning/hot.json?limit=3",
            json=sample_reddit_data,
            status=200,
        )

        result = fetch_reddit_data(subreddits=["MachineLearning"])
        assert len(result) == 2
        assert result[0]["title"] == "ML Post 1"
        assert result[0]["subreddit"] == "MachineLearning"
        assert result[0]["upvotes"] == 100

    @responses.activate
    def test_fetch_error_returns_empty(self):
        responses.add(
            responses.GET,
            "https://www.reddit.com/r/NonExistent/hot.json?limit=3",
            status=404,
        )

        result = fetch_reddit_data(subreddits=["NonExistent"])
        assert result == []

    @responses.activate
    def test_fetch_multiple_subreddits(self, sample_reddit_data):
        for sub in ["MachineLearning", "artificial"]:
            responses.add(
                responses.GET,
                f"https://www.reddit.com/r/{sub}/hot.json?limit=3",
                json=sample_reddit_data,
                status=200,
            )

        result = fetch_reddit_data(subreddits=["MachineLearning", "artificial"])
        assert len(result) == 4  # 2 per subreddit

    @responses.activate
    def test_forbidden_skips_reddit(self):
        """A 403 blocks the whole domain, so the rest is skipped too."""
        responses.add(
            responses.GET,
            "https://www.reddit.com/r/MachineLearning/hot.json?limit=3",
            status=403,
        )
        responses.add(
            responses.GET,
            "https://www.reddit.com/r/artificial/hot.json?limit=3",
            status=403,
        )

        result = fetch_reddit_data(subreddits=["MachineLearning", "artificial"])

        assert result == []
        # The second subreddit is never requested.
        assert len(responses.calls) == 1

    @responses.activate
    def test_forbidden_is_not_retried(self):
        """Retrying a 403 only wastes time."""
        responses.add(
            responses.GET,
            "https://www.reddit.com/r/MachineLearning/hot.json?limit=3",
            status=403,
        )

        fetch_reddit_data(subreddits=["MachineLearning"])

        assert len(responses.calls) == 1

    @responses.activate
    def test_other_errors_are_reported(self, caplog):
        responses.add(
            responses.GET,
            "https://www.reddit.com/r/NonExistent/hot.json?limit=3",
            status=404,
        )

        result = fetch_reddit_data(subreddits=["NonExistent"])

        assert result == []
        # The log names the real status instead of an opaque retry wrapper.
        assert "404" in caplog.text
