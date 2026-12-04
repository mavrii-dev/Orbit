import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import schedule

from Backend.config import load_config, save_to_history
from Backend.digest_generator import DigestGenerationError, generate_digest
from Backend.emailer import send_digest
from Backend.sources import get_enabled_sources

logger = logging.getLogger(__name__)


def orchestrate_fetch(source_states: dict) -> tuple[dict[str, str], dict[str, str]]:
    """Fetch every enabled source in parallel.

    Returns (fetch_results, source_status):
      - fetch_results maps a source key to its formatted raw section
      - source_status maps a source key to "ok" or "error: <reason>"

    A failing source never stops the other sources.
    """
    plugins = get_enabled_sources(source_states)
    fetch_results: dict[str, str] = {}
    source_status: dict[str, str] = {}

    with ThreadPoolExecutor(max_workers=max(1, len(plugins))) as executor:
        futures = {executor.submit(plugin.fetch): plugin for plugin in plugins}

        for future in as_completed(futures):
            plugin = futures[future]
            key = plugin.key

            try:
                data = future.result()
            except Exception as e:
                logger.error("Failed to fetch %s: %s", key, e)
                fetch_results[key] = ""
                source_status[key] = f"error: {e}"
                continue

            try:
                fetch_results[key] = plugin.format_raw(data)
                source_status[key] = "ok"
            except Exception as e:
                logger.error("Failed to format %s: %s", key, e)
                fetch_results[key] = ""
                source_status[key] = f"error: {e}"

    # Keep the configured source order so the prompt stays deterministic.
    ordered_results = {p.key: fetch_results.get(p.key, "") for p in plugins}
    ordered_status = {p.key: source_status.get(p.key, "error: unknown") for p in plugins}
    return ordered_results, ordered_status


def build_raw_text(fetch_results: dict[str, str]) -> str:
    """Concatenate the formatted source sections into the raw prompt payload."""
    return "\n".join(
        section.strip("\n")
        for section in fetch_results.values()
        if section and section.strip()
    )


def run_digest() -> dict[str, bool] | None:
    """Fetch all sources in parallel, generate digest, and send.

    Returns per-channel send results, or None on failure.
    """
    logger.info("Running Orbit digest agent...")

    config = load_config()
    email = config.get("email", "")
    if not email:
        logger.error("No email found in config")
        return None

    source_states = config.get("source_states", {
        "hf": True, "reddit": True, "devto": True, "trending": True,
    })

    fetch_results, source_status = orchestrate_fetch(source_states)
    logger.info("Source status: %s", source_status)

    try:
        digest = generate_digest(raw=build_raw_text(fetch_results))
    except DigestGenerationError as e:
        # Nothing is sent and nothing is saved to the history: a failed
        # generation is not a digest.
        logger.error("Digest generation failed — nothing was sent: %s", e)
        return None

    results = send_digest(email, digest)
    logger.info("Digest sent. Results: %s", results)

    if any(results.values()):
        save_to_history(digest)

    return results


def start_scheduler() -> None:
    """Start the scheduler loop (runs in a background thread).

    The schedule time is re-read from the config on every iteration so that a
    change made in Settings takes effect without restarting the app.
    """
    active_time: str | None = None

    while True:
        config = load_config()
        schedule_time = config.get("schedule_time", "08:00")

        if schedule_time != active_time:
            schedule.clear()
            schedule.every().day.at(schedule_time).do(run_digest)
            active_time = schedule_time
            logger.info("Scheduler set — digest will run at %s daily", schedule_time)

        schedule.run_pending()
        time.sleep(60)


if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)
    run_digest()
