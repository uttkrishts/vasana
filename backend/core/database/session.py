"""Database session management for the Health Summary System."""

import logging
from contextlib import contextmanager
from typing import Generator
from sqlalchemy import create_engine, text, Engine
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.exc import SQLAlchemyError

from backend.config.settings import settings
from .base import Base

logger = logging.getLogger(__name__)

# Global engine and session factory
_engine: Engine = None
_SessionLocal: sessionmaker = None


def get_engine() -> Engine:
    """Get or create the database engine."""
    global _engine
    if _engine is None:
        connection_string = settings.database.connection_string
        logger.info(f"Creating database engine for: {settings.database.host}:{settings.database.port}/{settings.database.name}")
        
        _engine = create_engine(
            connection_string,
            echo=settings.server.debug,  # Log SQL queries in debug mode
            pool_pre_ping=True,  # Verify connections before use
            pool_recycle=3600,   # Recycle connections after 1 hour
            pool_size=10,        # Connection pool size
            max_overflow=20      # Max overflow connections
        )
    return _engine


def get_session_factory() -> sessionmaker:
    """Get or create the session factory."""
    global _SessionLocal
    if _SessionLocal is None:
        engine = get_engine()
        _SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return _SessionLocal


def get_db_session() -> Session:
    """
    Get a new database session.
    This is the main function to use for getting database sessions.
    """
    SessionLocal = get_session_factory()
    return SessionLocal()


@contextmanager
def get_db_session_context() -> Generator[Session, None, None]:
    """
    Context manager for database sessions with automatic cleanup.
    
    Usage:
        with get_db_session_context() as db:
            # Use db session
            member = db.query(Member).filter_by(member_id="123").first()
    """
    db = get_db_session()
    try:
        yield db
        db.commit()
    except SQLAlchemyError as e:
        logger.error(f"Database error: {e}")
        db.rollback()
        raise
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        db.rollback()
        raise
    finally:
        db.close()


def init_database() -> None:
    """
    Initialize the database by creating all tables.
    This should be called once when the application starts.
    """
    try:
        engine = get_engine()
        logger.info("Creating database tables...")
        
        # Create all tables
        Base.metadata.create_all(bind=engine)
        
        logger.info("Database tables created successfully")
        
        # Test the connection
        with get_db_session_context() as db:
            # Simple query to test connection
            db.execute("SELECT 1")
            logger.info("Database connection test successful")
            
    except Exception as e:
        logger.error(f"Failed to initialize database: {e}")
        raise


def drop_all_tables() -> None:
    """
    Drop all tables. Use with caution!
    This is mainly for development and testing.
    """
    try:
        engine = get_engine()
        logger.warning("Dropping all database tables...")
        Base.metadata.drop_all(bind=engine)
        logger.warning("All tables dropped")
    except Exception as e:
        logger.error(f"Failed to drop tables: {e}")
        raise


class DatabaseService:
    """
    Service class for common database operations.
    """
    
    def __init__(self):
        self.SessionLocal = get_session_factory()
    
    @contextmanager
    def get_session(self) -> Generator[Session, None, None]:
        """Get a database session with context management."""
        db = self.SessionLocal()
        try:
            yield db
            db.commit()
        except SQLAlchemyError as e:
            logger.error(f"Database error in service: {e}")
            db.rollback()
            raise
        except Exception as e:
            logger.error(f"Unexpected error in service: {e}")
            db.rollback()
            raise
        finally:
            db.close()
    
    def health_check(self) -> bool:
        """Check if database is accessible."""
        try:
            with self.get_session() as db:
                db.execute("SELECT 1")
            return True
        except Exception as e:
            logger.error(f"Database health check failed: {e}")
            return False


# Global database service instance
db_service = DatabaseService()
