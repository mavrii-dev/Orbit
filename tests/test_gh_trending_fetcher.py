"""Tests for the GitHub Trending scraper."""

import pytest
import responses

from Backend.gh_trending_fetcher import (
    GH_TRENDING_BASE_URL,
    UNKNOWN_STARS,
    _extract_stars,
    fetch_gh_trending,
)

# A trimmed down copy of the current github.com/trending row markup.
TRENDING_HTML = """
<html><body>
<article class="Box-row">
  <h2><a href="/owner/repo">owner / repo</a></h2>
  <p>A short description</p>
  <div class="f6">
    <a href="/owner/repo/stargazers" class="tmp-mr-3 Link Link--muted d-inline-block">
      <svg aria-label="star" class="octicon octicon-star"><path d="M8 .25"></path></svg>
      32,737
    </a>
    <a href="/owner/repo/forks" class="tmp-mr-3 Link Link--muted d-inline-block">
      <svg aria-label="repo-forked" class="octicon octicon-repo-forked"><path d="M5 5.372"></path></svg>
      3,283
    </a>
    <span class="d-inline-block float-sm-right">
      <svg aria-hidden="true" class="octicon octicon-star"><path d="M8 .25"></path></svg>
      1,593 stars today
    </span>
  </div>
</article>
</body></html>
"""


class TestExtractStars:
    def _article(self, html: str):
        from bs4 import BeautifulSoup
        return BeautifulSoup(html, "html.parser").select_one("article.Box-row")

    def test_stars_are_read_from_the_stargazers_link(self):
        article = self._article(TRENDING_HTML)
        assert _extract_stars(article) == "32,737"

    def test_fork_count_is_not_used(self):
        article = self._article(TRENDING_HTML)
        assert _extract_stars(article) != "3,283"

    def test_stars_today_span_is_not_used(self):
        article = self._article(TRENDING_HTML)
        assert _extract_stars(article) != "1,593 stars today"

    def test_falls_back_to_the_star_icon(self):
        """The href may change, the star icon is a second anchor."""
        html = """
        <article class="Box-row">
          <a href="/owner/repo/stargazers-list">
            <svg aria-label="star" class="octicon octicon-star"></svg>
            1,234
          </a>
        </article>
        """
        assert _extract_stars(self._article(html)) == "1,234"

    def test_missing_stars_falls_back_to_dash(self):
        html = """
        <article class="Box-row">
          <h2><a href="/owner/repo">owner / repo</a></h2>
        </article>
        """
        assert _extract_stars(self._article(html)) == UNKNOWN_STARS
        assert UNKNOWN_STARS == "—"


class TestFetchGhTrending:
    @responses.activate
    def test_fetch_parses_repos(self):
        responses.add(
            responses.GET,
            f"{GH_TRENDING_BASE_URL}/python?since=daily",
            body=TRENDING_HTML,
            status=200,
        )

        repos = fetch_gh_trending(languages=["python"])

        assert len(repos) == 1
        assert repos[0]["name"] == "owner/repo"
        assert repos[0]["url"] == "https://github.com/owner/repo"
        assert repos[0]["description"] == "A short description"
        assert repos[0]["stars"] == "32,737"
        assert repos[0]["language"] == "python"

    @responses.activate
    def test_fetch_error_returns_empty(self):
        responses.add(
            responses.GET,
            f"{GH_TRENDING_BASE_URL}/python?since=daily",
            status=500,
        )

        assert fetch_gh_trending(languages=["python"]) == []
