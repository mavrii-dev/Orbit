import logging
import os
from functools import lru_cache

from dotenv import load_dotenv
from tenacity import retry, stop_after_attempt, wait_exponential

from Backend.sources import get_source

load_dotenv()

logger = logging.getLogger(__name__)

ASSISTANT_NAME = "Orbit"


@lru_cache(maxsize=1)
def _get_llm_client():
    """Lazily create the LLM client based on config."""
    from Backend.config import LLM_DEFAULT_MODELS, get_llm_provider, load_config

    config = load_config()
    provider = get_llm_provider()
    model = config.get("llm_model") or LLM_DEFAULT_MODELS.get(provider, "llama-3.3-70b-versatile")

    if provider == "groq":
        from groq import Groq
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise ValueError("GROQ_API_KEY is not set. Please add it to your .env file.")
        return {"client": Groq(api_key=api_key), "provider": "groq", "model": model}

    # Use litellm for any other provider (openai, anthropic, ollama, etc.)
    import litellm
    return {"client": litellm, "provider": provider, "model": model}


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=10))
def _call_llm(prompt: str, temperature: float = 0.5) -> str:
    """Call the configured LLM provider and return the response text."""
    llm = _get_llm_client()
    provider = llm["provider"]
    model = llm["model"]

    if provider == "groq":
        response = llm["client"].chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=temperature,
        )
        return response.choices[0].message.content

    # litellm handles all other providers
    import litellm
    response = litellm.completion(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=temperature,
    )
    return response.choices[0].message.content


def _short_error(error: Exception, limit: int = 200) -> str:
    """Summarise an error as a single short line.

    Tenacity wraps the original failure in a RetryError, so the underlying
    cause is preferred when it is available.
    """
    last_attempt = getattr(error, "last_attempt", None)
    if last_attempt is not None:
        cause = last_attempt.exception()
        if cause is not None:
            error = cause

    message = " ".join(str(error).split())
    if not message:
        message = error.__class__.__name__
    return message[:limit]


def format_source_data(
    digest_data: list[dict] | None = None,
    hf_data: dict[str, list[dict]] | None = None,
    reddit_data: list[dict] | None = None,
    devto_data: list[dict] | None = None,
    gh_trending: list[dict] | None = None,
) -> str:
    """Format per-source data into the raw prompt payload.

    Backwards compatible helper for callers that still hold the data of each
    source separately. The formatting itself lives in the source plugins, so
    there is exactly one implementation per source.
    """
    sources = (
        ("github", digest_data),
        ("hf", hf_data),
        ("reddit", reddit_data),
        ("devto", devto_data),
        ("trending", gh_trending),
    )

    sections: list[str] = []
    for key, data in sources:
        if not data:
            continue
        plugin = get_source(key)
        if plugin is None:
            continue
        text = plugin.format_raw(data)
        if text:
            sections.append(text)

    return "\n".join(sections)


def generate_digest(
    raw: str | None = None,
    *,
    digest_data: list[dict] | None = None,
    hf_data: dict[str, list[dict]] | None = None,
    reddit_data: list[dict] | None = None,
    devto_data: list[dict] | None = None,
    gh_trending: list[dict] | None = None,
) -> str:
    """Generate an AI-summarized digest from aggregated source data.

    `raw` is the concatenated output of `SourcePlugin.format_raw` for every
    enabled source and is the preferred input. The per-source keyword
    arguments are kept for backwards compatibility and are formatted through
    the matching source plugins.
    """
    if raw is None:
        raw = format_source_data(
            digest_data=digest_data,
            hf_data=hf_data,
            reddit_data=reddit_data,
            devto_data=devto_data,
            gh_trending=gh_trending,
        )

    if not raw.strip():
        return "No activity found in the last 24 hours."

    prompt = f"""
You are a developer assistant called {ASSISTANT_NAME}. Below is aggregated data from multiple sources.
Write a clean, concise daily digest for a developer. Be professional but friendly.
Sections to include (only if data exists): GitHub Activity, HuggingFace Trending, Reddit Highlights, Dev.to Articles, GitHub Trending.
Keep it skimmable. Use short bullet points. Use Markdown formatting (headers, bold, bullets).

Raw Data:
{raw}

Write the digest now along with the links:
"""

    try:
        return _call_llm(prompt)
    except Exception as e:
        logger.error("LLM generation failed: %s", e)
        logger.debug("Raw data of the failed digest generation:\n%s", raw)
        return (
            f"Digest generation failed: {_short_error(e)}. "
            "Raw data has been logged."
        )


if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)
    result = generate_digest(
        digest_data=[{"repo": "test/repo", "url": "https://github.com/test/repo",
                       "commits": [], "issues": [], "pulls": []}]
    )
    print(result)
