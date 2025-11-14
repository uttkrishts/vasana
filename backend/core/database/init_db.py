"""Database initialization script."""

import logging
import sys
from pathlib import Path

# Add the project root to the Python path
project_root = Path(__file__).parent.parent.parent.parent
sys.path.insert(0, str(project_root))

from backend.core.database.session import init_database, drop_all_tables
from backend.config.settings import settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def main():
    """Initialize the database with all tables."""
    try:
        logger.info("Starting database initialization...")
        logger.info(f"Database: {settings.database.host}:{settings.database.port}/{settings.database.name}")
        
        # Initialize database (create tables)
        init_database()
        
        logger.info("✅ Database initialization completed successfully!")
        
    except Exception as e:
        logger.error(f"❌ Database initialization failed: {e}")
        sys.exit(1)


def reset_database():
    """Reset the database by dropping and recreating all tables."""
    try:
        logger.warning("⚠️  RESETTING DATABASE - This will delete all data!")
        
        # Drop all tables
        drop_all_tables()
        
        # Recreate tables
        init_database()
        
        logger.info("✅ Database reset completed successfully!")
        
    except Exception as e:
        logger.error(f"❌ Database reset failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Database initialization script")
    parser.add_argument(
        "--reset", 
        action="store_true", 
        help="Reset database (drop and recreate all tables)"
    )
    
    args = parser.parse_args()
    
    if args.reset:
        reset_database()
    else:
        main()
