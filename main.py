import logging
import os
import sys
import threading
from logging.handlers import RotatingFileHandler

from dotenv import load_dotenv

from Backend.config import get_required_env_keys

load_dotenv()

logger = logging.getLogger("orbit")

LOG_DIR = os.path.join(os.path.expanduser("~"), ".orbit", "logs")
LOG_FILE = os.path.join(LOG_DIR, "orbit.log")


def _setup_file_logging() -> None:
    """Log to a rotating file next to the console output.

    The packaged app runs without a console (Orbit.spec sets console=False),
    so the log file is the only place where problems can be inspected.
    """
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        handler = RotatingFileHandler(
            LOG_FILE,
            maxBytes=1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%H:%M:%S",
        ))
        logging.getLogger().addHandler(handler)
        logger.info("Logging to %s", LOG_FILE)
    except OSError as e:
        logger.warning("Could not open the log file %s: %s", LOG_FILE, e)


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


def _import_dependencies():
    """Import the GUI and scheduler, with a helpful message when deps are missing.

    The app is often started with the system Python, which does not have the
    project dependencies installed. A raw ModuleNotFoundError traceback does
    not say what to do about it.
    """
    try:
        from PyQt6.QtWidgets import QApplication

        from Backend.scheduler import start_scheduler
        from Frontend.GUI import FirstRunWizard, MainWindow
    except ModuleNotFoundError as e:
        logger.error("Missing dependency: %s", e.name)
        print(
            f"\nOrbit is missing the '{e.name}' package.\n"
            "The dependencies are not installed for this Python.\n\n"
            "Install them and start the app again:\n\n"
            "    uv sync\n"
            "    uv run python main.py\n\n"
            "Or activate the project environment first:\n\n"
            "    source .venv/bin/activate\n"
            "    python main.py\n",
            file=sys.stderr,
        )
        sys.exit(1)

    return QApplication, start_scheduler, FirstRunWizard, MainWindow


def main():
    # Configure logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    _setup_file_logging()
    logger.info("Starting Orbit...")

    QApplication, start_scheduler, FirstRunWizard, MainWindow = _import_dependencies()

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
