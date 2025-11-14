"""Cache database session management for the Health Summary System."""

import logging
from contextlib import contextmanager
from typing import Generator
from sqlalchemy import create_engine, text, Engine
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.exc import SQLAlchemyError

from backend.config.settings import settings

logger = logging.getLogger(__name__)

# Global cache database engine and session factory
_cache_engine: Engine = None
_CacheSessionLocal: sessionmaker = None


def get_cache_engine() -> Engine:
    """Get or create the cache database engine."""
    global _cache_engine
    if _cache_engine is None:
        logger.info("Creating cache database engine...")
        connection_string = settings.cache_database.connection_string
        logger.info(f"Cache database connection string: {connection_string.replace(settings.cache_database.password, '***')}")
        
        _cache_engine = create_engine(
            connection_string,
            pool_pre_ping=True,
            pool_recycle=300,
            echo=False,  # Set to True for SQL debugging
            future=True
        )
        logger.info("Cache database engine created successfully")
    
    return _cache_engine


def get_cache_session_factory() -> sessionmaker:
    """Get or create the cache database session factory."""
    global _CacheSessionLocal
    if _CacheSessionLocal is None:
        logger.info("Creating cache database session factory...")
        engine = get_cache_engine()
        _CacheSessionLocal = sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=engine,
            future=True
        )
        logger.info("Cache database session factory created successfully")
    
    return _CacheSessionLocal


def get_cache_db_session() -> Session:
    """Create a new cache database session."""
    SessionLocal = get_cache_session_factory()
    return SessionLocal()


@contextmanager
def get_cache_db_session_context() -> Generator[Session, None, None]:
    """
    Context manager for cache database sessions.
    Automatically handles session lifecycle and error handling.
    """
    session = get_cache_db_session()
    try:
        yield session
        session.commit()
    except Exception as e:
        session.rollback()
        logger.error(f"Cache database session error: {e}")
        raise
    finally:
        session.close()


def init_cache_database():
    """
    Initialize the cache database by creating all tables.
    This should be called during application startup.
    """
    try:
        logger.info("Initializing cache database...")
        
        # Import Base here to avoid circular imports
        from .base import Base
        
        # Get engine
        engine = get_cache_engine()
        
        # Create all tables
        logger.info("Creating cache database tables...")
        Base.metadata.create_all(bind=engine)
        logger.info("Cache database tables created successfully")
        
        # Test connection
        logger.info("Testing cache database connection...")
        with get_cache_db_session_context() as db:
            # Simple query to test connection
            db.execute(text("SELECT 1"))
            logger.info("Cache database connection test successful")
        
        logger.info("✅ Cache database initialization complete")
        
    except Exception as e:
        logger.error(f"❌ Cache database initialization failed: {e}")
        raise


def reset_cache_database():
    """
    Reset the cache database by dropping and recreating all tables.
    WARNING: This will delete all cached data!
    """
    try:
        logger.warning("🚨 Resetting cache database - all cached data will be lost!")
        
        # Import Base here to avoid circular imports
        from .base import Base
        
        # Get engine
        engine = get_cache_engine()
        
        # Drop all tables
        logger.info("Dropping all cache database tables...")
        Base.metadata.drop_all(bind=engine)
        
        # Recreate all tables
        logger.info("Recreating cache database tables...")
        Base.metadata.create_all(bind=engine)
        
        logger.info("✅ Cache database reset complete")
        
    except Exception as e:
        logger.error(f"❌ Cache database reset failed: {e}")
        raise


def close_cache_database_connections():
    """Close all cache database connections and dispose of the engine."""
    global _cache_engine, _CacheSessionLocal
    
    try:
        if _cache_engine:
            logger.info("Closing cache database connections...")
            _cache_engine.dispose()
            _cache_engine = None
            _CacheSessionLocal = None
            logger.info("Cache database connections closed")
    except Exception as e:
        logger.error(f"Error closing cache database connections: {e}")
