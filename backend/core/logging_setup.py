"""Centralized logging configuration for both the server and RQ workers.

This module ensures consistent logging setup across all processes:
- The FastAPI server (via main.py)
- RQ worker processes (via workers.py)

Call `setup_logging()` early in any process entry-point to guarantee
that all `logging.getLogger(__name__)` loggers have proper handlers.
"""

import logging
import sys
from pathlib import Path

_logging_configured = False


def setup_logging(*, debug: bool = False) -> None:
    """
    Configure the root logger with stdout + file handlers.

    Safe to call multiple times — subsequent calls are no-ops.

    Args:
        debug: If True, set root level to DEBUG; otherwise INFO.
    """
    global _logging_configured
    if _logging_configured:
        return

    # Ensure logs directory exists
    project_root = Path(__file__).parent.parent.parent
    logs_dir = project_root / "logs"
    logs_dir.mkdir(exist_ok=True)

    level = logging.DEBUG if debug else logging.INFO

    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(logs_dir / "app.log"),
        ],
        force=True,  # Override any pre-existing root config (e.g. RQ's default)
    )

    # Enable debug logging for orchestrator
    logging.getLogger("backend.core.orchestrator").setLevel(logging.DEBUG)

    _logging_configured = True
