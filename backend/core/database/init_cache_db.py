#!/usr/bin/env python3
"""
Initialize the cache database for the Health Summary System.
This script creates all necessary tables in the cache database.
"""

import logging
import sys
from pathlib import Path

# Add the project root to the Python path
project_root = Path(__file__).parent.parent.parent.parent
sys.path.insert(0, str(project_root))

from backend.core.database.cache_session import (
    init_cache_database,
    reset_cache_database,
)

# Configure logging
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)

logger = logging.getLogger(__name__)


def main():
    """Main function to initialize the cache database."""
    logger.info("🚀 Starting cache database initialization...")

    try:
        # Initialize the cache database
        init_cache_database()
        logger.info("✅ Cache database initialization completed successfully!")

    except Exception as e:
        logger.error(f"❌ Cache database initialization failed: {e}")
        sys.exit(1)


def reset():
    """Reset the cache database (WARNING: This will delete all cached data!)."""
    logger.warning("🚨 Starting cache database reset...")

    try:
        # Reset the cache database
        reset_cache_database()
        logger.info("✅ Cache database reset completed successfully!")

    except Exception as e:
        logger.error(f"❌ Cache database reset failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Initialize or reset the cache database"
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Reset the cache database (WARNING: This will delete all cached data!)",
    )

    args = parser.parse_args()

    if args.reset:
        # Ask for confirmation before resetting
        response = input(
            "⚠️  This will delete all cached summaries and analyses. Are you sure? (yes/no): "
        )
        if response.lower() in ["yes", "y"]:
            reset()
        else:
            logger.info("Cache database reset cancelled.")
    else:
        main()
