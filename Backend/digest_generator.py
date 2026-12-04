import logging
import os
from functools import lru_cache

from dotenv import load_dotenv
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from Backend.http_utils import describe_error, http_status, is_transient, unwrap_exception
from Backend.sources import get_source

load_dotenv()

logger = logging.getLogger(__name__)

ASSISTANT_NAME = "Orbit"


class DigestGenerationError(Exception):
    """Raised when the LLM could not produce a digest.

    The failure is reported to the user instead of being sent as a digest.
    """


# Model families that cannot answer a chat prompt.
_NON_CHAT_MODEL_MARKERS = ("whisper", "prompt-guard", "safeguard", "guard-")

# The model that was substituted at runtime because the provider dropped the
# configured one. The GUI uses it to tell an automatic replacement apart from
# a model the user chose.
_runtime_model: str | None = None


def get_runtime_model() -> str | None:
    """Return the model that was substituted at runtime, if any."""
    return _runtime_model


@lru_cache(maxsize=1)
def _get_llm_client():
    """Lazily create the LLM client based on config."""
    from Backend.config import LLM_DEFAULT_MODELS, get_llm_provider, load_config

    config = load_config()
    provider = get_llm_provider()
    model = config.get("llm_model") or LLM_DEFAULT_MODELS.get(provider, "")

    if provider == "groq":
        from groq import Groq
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise ValueError("GROQ_API_KEY is not set. Please add it to your .env file.")
        return {"client": Groq(api_key=api_key), "provider": "groq", "model": model}

    # Use litellm for any other provider (openai, anthropic, ollama, etc.)
    import litellm
    return {"client": litellm, "provider": provider, "model": model}


def _should_retry(exc: Exception) -> bool:
    """Retry transient provider failures only."""
    if isinstance(exc, ValueError):
        # A configuration problem, retrying cannot help.
        return False
    return is_transient(exc)


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(min=1, max=10),
    retry=retry_if_exception(_should_retry),
)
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
    return describe_error(error, limit=limit)


def _is_model_missing(exc: BaseException) -> bool:
    """True when the provider rejected the model name itself."""
    if http_status(exc) == 404:
        return True

    text = str(unwrap_exception(exc)).lower()
    return (
        "does not exist" in text
        or "model_not_found" in text
        or "model not found" in text
    )


def _list_groq_models() -> list[str]:
    """Return the model ids the Groq account can use."""
    from groq import Groq

    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return []

    client = Groq(api_key=api_key)
    return sorted(model.id for model in client.models.list().data)


def _pick_replacement_model(current_model: str) -> str | None:
    """Choose a chat model the provider still serves.

    Returns None when no usable replacement could be found.
    """
    from Backend.config import LLM_DEFAULT_MODELS, get_llm_provider

    provider = get_llm_provider()
    if provider != "groq":
        # Other providers are reached through LiteLLM, whose configured
        # default is the best guess available here.
        return LLM_DEFAULT_MODELS.get(provider)

    try:
        models = _list_groq_models()
    except Exception as e:
        logger.warning("Could not list the available Groq models: %s", describe_error(e))
        return None

    chat_models = [
        m for m in models
        if not any(marker in m.lower() for marker in _NON_CHAT_MODEL_MARKERS)
    ]
    if not chat_models:
        return None

    default = LLM_DEFAULT_MODELS.get(provider)
    if default in chat_models:
        return default
    if current_model in chat_models:
        return current_model

    gpt_oss = next((m for m in chat_models if "gpt-oss" in m), None)
    return gpt_oss or chat_models[0]


def _switch_model(new_model: str) -> None:
    """Persist a replacement model so it survives a restart."""
    global _runtime_model

    from Backend.config import load_config, save_config

    config = load_config()
    _runtime_model = new_model
    if config.get("llm_model") == new_model:
        return

    config["llm_model"] = new_model
    save_config(config)
    _get_llm_client.cache_clear()
    logger.warning("Model switched to %r and saved to the config", new_model)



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
        if _is_model_missing(e):
            replaced = _handle_missing_model(prompt, e)
            if replaced is not None:
                return replaced

        logger.error("LLM generation failed: %s", describe_error(e))
        logger.debug("Raw data of the failed digest generation:\n%s", raw)
        raise DigestGenerationError(
            f"Digest generation failed: {describe_error(e)}"
        ) from e


def _handle_missing_model(prompt: str, error: BaseException) -> str | None:
    """Move to a model the provider still serves and retry the prompt.

    Returns the generated digest, or None when no replacement is available.
    """
    try:
        current = _get_llm_client()["model"]
    except Exception:
        current = ""

    replacement = _pick_replacement_model(current)
    if not replacement:
        logger.error("LLM generation failed: %s", describe_error(error))
        return None

    logger.warning(
        "Model %r is no longer available — switching to %r", current, replacement
    )
    _switch_model(replacement)

    try:
        return _call_llm(prompt)
    except Exception as e:
        logger.error("LLM generation failed: %s", describe_error(e))
        raise DigestGenerationError(
            f"Digest generation failed: {describe_error(e)}"
        ) from e


if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)
    result = generate_digest(
        digest_data=[{"repo": "test/repo", "url": "https://github.com/test/repo",
                       "commits": [], "issues": [], "pulls": []}]
    )
    print(result)
