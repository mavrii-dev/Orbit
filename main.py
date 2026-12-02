import logging
import os
import sys
import threading

from dotenv import load_dotenv

from Backend.config import get_required_env_keys

load_dotenv()

logger = logging.getLogger("orbit")


def _check_env_keys() -> bool:
    """Check if the required .env keys are present. Returns True if all set.

    The required keys depend on the configured LLM provider: only the key of
    the selected provider is needed, so users of OpenAI, Anthropic or Ollama
    are not blocked by a missing GROQ_API_KEY.
    """
    missing = [key for key in get_required_env_keys() if not os.getenv(key)]
    if missing:
        logger.info("Missing .env keys: %s", ", ".join(missing))
        return False
    return True


def main():
    # Configure logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    logger.info("Starting Orbit...")

    from PyQt6.QtWidgets import QApplication

    from Backend.scheduler import start_scheduler
    from Frontend.GUI import FirstRunWizard, MainWindow

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)  # Keep running in tray

    # Show first-run wizard if .env keys are missing
    if not _check_env_keys():
        logger.info("Missing .env keys — showing setup wizard")
        wizard = FirstRunWizard()
        if wizard.exec() != 1:  # Rejected
            sys.exit(0)
        # Re-load env after wizard saves
        load_dotenv(override=True)
        if not _check_env_keys():
            logger.warning("Some required keys are still missing — digests may fail.")

    # Start scheduler in background thread
    scheduler_thread = threading.Thread(target=start_scheduler, daemon=True)
    scheduler_thread.start()

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()