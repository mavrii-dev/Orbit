import json
import logging
import os

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "Frontend", "Data")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
HISTORY_PATH = os.path.join(DATA_DIR, "history.json")

DEFAULT_CONFIG = {
    "email": "",
    "repos": [],
    "source_states": {
        "hf": True,
        "reddit": True,
        "devto": True,
        "trending": True,
    },
    "schedule_time": "08:00",
    "subreddits": ["MachineLearning", "artificial", "learnpython"],
    "devto_tags": ["python", "ai", "machinelearning"],
    "trending_languages": ["python"],
    "llm_provider": "groq",
    "llm_model": "llama-3.3-70b-versatile",
    "notification_channels": ["email"],
    "slack_webhook_url": "",
    "discord_webhook_url": "",
}

# Environment variables for the webhook channels. They are used when the
# GUI-saved config has no URL, so a .env-only setup works out of the box.
WEBHOOK_ENV_KEYS = {
    "slack": "SLACK_WEBHOOK_URL",
    "discord": "DISCORD_WEBHOOK_URL",
}

# Keys that are always needed, independent of the LLM provider.
REQUIRED_ENV_KEYS = ["GITHUB_TOKEN", "GMAIL_USER", "GMAIL_APP_PASSWORD"]

# The API key each LLM provider needs. Ollama runs locally and needs none.
LLM_PROVIDER_KEYS = {
    "groq": "GROQ_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "ollama": "",
}

# Default model per provider, used when the provider changes.
LLM_DEFAULT_MODELS = {
    "groq": "llama-3.3-70b-versatile",
    "openai": "gpt-4o-mini",
    "anthropic": "claude-3-5-haiku-latest",
    "ollama": "ollama/llama3.2",
}


def load_config() -> dict:
    """Load config from disk, creating with defaults if missing."""
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r") as f:
                cfg = json.load(f)
            # Merge in any new default keys that don't exist yet
            for key, value in DEFAULT_CONFIG.items():
                if key not in cfg:
                    cfg[key] = value
            return cfg
        except (json.JSONDecodeError, OSError) as e:
            logger.error("Failed to load config: %s", e)
    return dict(DEFAULT_CONFIG)


def save_config(cfg: dict) -> None:
    """Persist config to disk."""
    os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
    try:
        with open(CONFIG_PATH, "w") as f:
            json.dump(cfg, f, indent=4)
    except OSError as e:
        logger.error("Failed to save config: %s", e)


def ensure_config() -> None:
    """Create config file with defaults if it doesn't exist."""
    if not os.path.exists(CONFIG_PATH):
        save_config(DEFAULT_CONFIG)
        logger.info("Created default config at %s", CONFIG_PATH)


def get_webhook_url(channel: str) -> str:
    """Return the webhook URL for a notification channel.

    The URL saved in the GUI (config.json) wins. When it is empty, the
    matching environment variable is used instead, so a .env-only setup
    keeps working without opening the Settings tab.
    """
    name = (channel or "").strip().lower()
    if not name:
        return ""

    url = str(load_config().get(f"{name}_webhook_url", "") or "").strip()
    if url:
        return url

    env_key = WEBHOOK_ENV_KEYS.get(name)
    if env_key:
        return str(os.getenv(env_key, "") or "").strip()
    return ""


def get_llm_provider() -> str:
    """Return the configured LLM provider (defaults to groq)."""
    provider = str(load_config().get("llm_provider", "groq")).strip().lower()
    return provider or "groq"


def get_llm_provider_key(provider: str | None = None) -> str:
    """Return the API key the given provider needs (empty when it needs none).

    Unknown providers fall back to the default provider's key.
    """
    name = (provider or get_llm_provider()).strip().lower()
    key = LLM_PROVIDER_KEYS.get(name)
    if key is None:
        logger.warning("Unknown LLM provider '%s', using the default provider's key", name)
        key = LLM_PROVIDER_KEYS["groq"]
    return key


def get_required_env_keys() -> list[str]:
    """Return the .env keys required for the configured LLM provider."""
    keys = list(REQUIRED_ENV_KEYS)
    provider_key = get_llm_provider_key()
    if provider_key:
        keys.append(provider_key)
    return keys


def load_history() -> list[dict]:
    """Load digest history from disk."""
    if os.path.exists(HISTORY_PATH):
        try:
            with open(HISTORY_PATH, "r") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            logger.error("Failed to load history: %s", e)
    return []


def save_to_history(digest_text: str) -> None:
    """Append a digest to history (max 30 entries)."""
    from datetime import datetime

    history = load_history()
    history.insert(0, {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "digest": digest_text,
    })
    history = history[:30]
    os.makedirs(os.path.dirname(HISTORY_PATH), exist_ok=True)
    try:
        with open(HISTORY_PATH, "w") as f:
            json.dump(history, f, indent=4)
    except OSError as e:
        logger.error("Failed to save history: %s", e)
