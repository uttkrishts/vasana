"""
Configuration management for the Health Summary System.
Loads settings from environment variables with validation.
"""

from pathlib import Path
from typing import List
from pydantic import Field
from pydantic_settings import BaseSettings
from dotenv import load_dotenv

# Get project root directory
PROJECT_ROOT = Path(__file__).parent.parent.parent
ENV_FILE = PROJECT_ROOT / ".env"

# Load environment variables from .env file
load_dotenv(ENV_FILE)


class DatabaseSettings(BaseSettings):
    """Main database configuration settings (for fetching source data)."""
    
    host: str = Field(default="localhost", alias="DB_HOST")
    port: int = Field(default=5432, alias="DB_PORT")
    name: str = Field(default="vasana", alias="DB_NAME")
    user: str = Field(default="postgres", alias="DB_USER")
    password: str = Field(default="", alias="DB_PASSWORD")
    db_schema: str = Field(default="public", alias="DB_SCHEMA")
    
    class Config:
        env_file = str(ENV_FILE)
        case_sensitive = False
        extra = "ignore"  # Ignore extra env vars
    
    @property
    def connection_string(self) -> str:
        """Generate PostgreSQL connection string."""
        return f"postgresql+psycopg2://{self.user}:{self.password}@{self.host}:{self.port}/{self.name}"
    
    @property
    def psycopg2_connection_params(self) -> dict:
        """Generate psycopg2 connection parameters."""
        return {
            "host": self.host,
            "port": self.port,
            "dbname": self.name,
            "user": self.user,
            "password": self.password,
        }


class CacheDatabaseSettings(BaseSettings):
    """Cache database configuration settings (for storing summaries and analyses)."""
    
    host: str = Field(default="localhost", alias="CACHE_DB_HOST")
    port: int = Field(default=5432, alias="CACHE_DB_PORT")
    name: str = Field(default="vasana_cache", alias="CACHE_DB_NAME")
    user: str = Field(default="postgres", alias="CACHE_DB_USER")
    password: str = Field(default="", alias="CACHE_DB_PASSWORD")
    db_schema: str = Field(default="public", alias="CACHE_DB_SCHEMA")
    
    class Config:
        env_file = str(ENV_FILE)
        case_sensitive = False
        extra = "ignore"  # Ignore extra env vars
    
    @property
    def connection_string(self) -> str:
        """Generate PostgreSQL connection string for cache database."""
        return f"postgresql+psycopg2://{self.user}:{self.password}@{self.host}:{self.port}/{self.name}"
    
    @property
    def psycopg2_connection_params(self) -> dict:
        """Generate psycopg2 connection parameters for cache database."""
        return {
            "host": self.host,
            "port": self.port,
            "dbname": self.name,
            "user": self.user,
            "password": self.password,
        }


class OpenAISettings(BaseSettings):
    """OpenAI API configuration settings."""
    
    api_key: str = Field(default="", alias="OPENAI_API_KEY")
    model_supervisor: str = Field(default="gpt-4.1", alias="OPENAI_MODEL_SUPERVISOR")
    model_worker: str = Field(default="gpt-4.1", alias="OPENAI_MODEL_WORKER")
    worker_max_concurrency: int = Field(default=6, alias="WORKER_MAX_CONCURRENCY")
    temperature_supervisor: float = Field(default=0.0, alias="TEMPERATURE_SUPERVISOR")
    temperature_worker: float = Field(default=0.0, alias="TEMPERATURE_WORKER")
    
    # Timeout settings (in seconds)
    timeout: int = Field(default=180, alias="OPENAI_TIMEOUT")  # 3 minutes
    max_retries: int = Field(default=2, alias="OPENAI_MAX_RETRIES")  # Reduce retries
    
    class Config:
        env_file = str(ENV_FILE)
        case_sensitive = False
        extra = "ignore"  # Ignore extra env vars


class ServerSettings(BaseSettings):
    """Server configuration settings."""
    
    host: str = Field(default="0.0.0.0", alias="HOST")
    port: int = Field(default=8001, alias="PORT")
    debug: bool = Field(default=False, alias="DEBUG")
    cors_origins: str = Field(
        default="http://localhost:3000,http://localhost:8000",
        alias="CORS_ORIGINS"
    )
    
    class Config:
        env_file = str(ENV_FILE)
        case_sensitive = False
        extra = "ignore"  # Ignore extra env vars
    
    @property
    def cors_origins_list(self) -> List[str]:
        """Parse CORS origins from comma-separated string."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


class AWSSettings(BaseSettings):
    """AWS S3 configuration settings."""
    
    access_key_id: str = Field(default="", alias="AWS_ACCESS_KEY_ID")
    secret_access_key: str = Field(default="", alias="AWS_SECRET_ACCESS_KEY")
    region: str = Field(default="us-east-1", alias="AWS_REGION")
    s3_bucket_name: str = Field(default="vasana-frontline-share", alias="S3_BUCKET_NAME")
    
    class Config:
        env_file = str(ENV_FILE)
        case_sensitive = False
        extra = "ignore"  # Ignore extra env vars


class Settings(BaseSettings):
    """Main application settings."""
    
    database: DatabaseSettings = DatabaseSettings()
    cache_database: CacheDatabaseSettings = CacheDatabaseSettings()
    openai: OpenAISettings = OpenAISettings()
    server: ServerSettings = ServerSettings()
    aws: AWSSettings = AWSSettings()
    
    class Config:
        env_file = str(ENV_FILE)
        case_sensitive = False
        extra = "ignore"  # Ignore extra env vars


# Global settings instance
settings = Settings()


# Validate critical settings on import
def validate_settings():
    """Validate that critical settings are properly configured."""
    errors = []
    
    if not settings.openai.api_key:
        errors.append("OPENAI_API_KEY is not set")
    
    if not settings.database.password:
        errors.append("DB_PASSWORD is not set")
    
    if errors:
        print("⚠️  Configuration warnings:")
        for error in errors:
            print(f"  - {error}")
        print("Some features may not work correctly.")


# Run validation on import
validate_settings()
