import logging

import requests
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from Backend.http_utils import describe_error, is_transient

logger = logging.getLogger(__name__)

HF_PAPERS_API = "https://huggingface.co/api/daily_papers"
HF_MODELS_API = "https://huggingface.co/api/models"

# The API rejects unknown sort values with "400 Invalid sort parameter".
# "trending" is not one of them; "trendingScore" is the trending ranking.
HF_MODELS_SORT = "trendingScore"


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(min=1, max=10),
    retry=retry_if_exception(is_transient),
)
def _fetch_papers() -> list[dict]:
    """Fetch trending HuggingFace papers."""
    res = requests.get(HF_PAPERS_API, timeout=10)
    res.raise_for_status()
    papers = res.json()[:5]
    return [
        {
            "title": p.get("paper", {}).get("title", "Unknown"),
            "url": f"https://huggingface.co/papers/{p.get('paper', {}).get('id', '')}",
            # The upvote count lives inside the "paper" object; some responses
            # expose it at the top level. Prefer the top-level value and fall
            # back to the nested one. "numComments" is a different metric.
            "upvotes": p.get("upvotes", p.get("paper", {}).get("upvotes", 0)),
        }
        for p in papers
    ]


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(min=1, max=10),
    retry=retry_if_exception(is_transient),
)
def _fetch_models() -> list[dict]:
    """Fetch trending HuggingFace models."""
    res = requests.get(
        HF_MODELS_API,
        params={"sort": HF_MODELS_SORT, "limit": 5},
        timeout=10,
    )
    res.raise_for_status()
    return [
        {
            "id": m.get("id", ""),
            "url": f"https://huggingface.co/{m.get('id', '')}",
            "downloads": m.get("downloads", 0),
            "likes": m.get("likes", 0),
        }
        for m in res.json()
    ]


def fetch_hf_data() -> dict[str, list[dict]]:
    """Fetch HuggingFace trending papers and models."""
    data: dict[str, list[dict]] = {"papers": [], "models": []}

    try:
        data["papers"] = _fetch_papers()
    except Exception as e:
        logger.error("HF Papers error: %s", describe_error(e))

    try:
        data["models"] = _fetch_models()
    except Exception as e:
        logger.error("HF Models error: %s", describe_error(e))

    return data


if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)
    d = fetch_hf_data()
    print("Papers:", len(d["papers"]))
    print("Models:", len(d["models"]))
