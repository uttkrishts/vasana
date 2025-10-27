"""Core services for the application."""

from backend.core.services.s3_service import S3Service, get_s3_service

__all__ = ['S3Service', 'get_s3_service']
