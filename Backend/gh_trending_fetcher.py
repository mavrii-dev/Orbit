import logging

import requests
from bs4 import BeautifulSoup
from bs4.element import Tag
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from Backend.config import load_config
from Backend.http_utils import describe_error, is_transient

logger = logging.getLogger(__name__)

GH_TRENDING_BASE_URL = "https://github.com/trending"

# Shown instead of a star count when the markup does not expose one.
UNKNOWN_STARS = "—"


def _extract_stars(article: Tag) -> str:
    """Extract the total star count of a trending repository.

    GitHub renders the count inside the link to the stargazers page, next to
    a star icon. The surrounding markup changes regularly, so more than one
    strategy is tried before giving up.
    """
    candidates = article.select("a[href$='/stargazers']")
    candidates += article.select("a:has(svg[aria-label='star'])")

    for link in candidates:
        text = link.get_text(strip=True)
        if text and text[0].isdigit():
            return text

    return UNKNOWN_STARS


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(min=1, max=10),
    retry=retry_if_exception(is_transient),
)
def _fetch_language_trending(language: str, since: str = "daily") -> list[dict]:
    """Fetch trending repos for a single language."""
    url = f"{GH_TRENDING_BASE_URL}/{language}?since={since}"
    res = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
    res.raise_for_status()

    soup = BeautifulSoup(res.text, "html.parser")
    articles = soup.select("article.Box-row")[:5]
    repos: list[dict] = []

    for article in articles:
        name_tag = article.select_one("h2 a")
        desc_tag = article.select_one("p")
        if name_tag:
            full_name = name_tag.get("href", "").strip("/")
            repos.append({
                "name": full_name,
                "url": f"https://github.com/{full_name}",
                "description": desc_tag.text.strip() if desc_tag else "No description",
                "stars": _extract_stars(article),
                "language": language,
            })

    return repos


def fetch_gh_trending(languages: list[str] | None = None) -> list[dict]:
    """Fetch trending repos for configured languages."""
    if languages is None:
        config = load_config()
        languages = config.get("trending_languages", ["python"])

    repos: list[dict] = []
    for lang in languages:
        try:
            repos.extend(_fetch_language_trending(lang))
        except Exception as e:
            logger.error("GitHub Trending error [%s]: %s", lang, describe_error(e))
    return repos


if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)
    repos = fetch_gh_trending()
    for r in repos:
        print(f"{r['name']} ⭐ {r['stars']} — {r['url']}")
