"""
AWS S3 service for file operations.
Handles downloading and uploading files to S3 buckets.
"""

import logging
from typing import Optional
import boto3
from botocore.exceptions import ClientError, NoCredentialsError
from backend.config.settings import settings

logger = logging.getLogger(__name__)


class S3Service:
    """Service for interacting with AWS S3."""
    
    def __init__(self):
        """Initialize S3 client with credentials from settings."""
        self.s3_client = boto3.client(
            's3',
            aws_access_key_id=settings.aws.access_key_id,
            aws_secret_access_key=settings.aws.secret_access_key,
            region_name=settings.aws.region
        )
        self.default_bucket = settings.aws.s3_bucket_name
    
    def get_file_from_url(self, s3_path: str, bucket: Optional[str] = None) -> Optional[bytes]:
        """
        Download a file from S3 and return its contents as bytes.
        
        Args:
            s3_path: S3 object key/path (can include bucket prefix or just the key)
            bucket: Optional bucket name (defaults to settings bucket)
            
        Returns:
            File contents as bytes, or None if file doesn't exist or download fails
        """
        # Parse the s3_path to extract bucket and key if provided together
        if s3_path.startswith('s3://'):
            # Handle s3:// URLs
            parts = s3_path.replace('s3://', '').split('/', 1)
            bucket = parts[0]
            key = parts[1] if len(parts) > 1 else ''
        elif '/' in s3_path and not bucket:
            # Check if path includes bucket prefix (e.g., "vasana-frontline-share/path/to/file")
            parts = s3_path.split('/', 1)
            # If first part looks like a bucket name, use it
            if parts[0] == self.default_bucket or parts[0].endswith('-share'):
                bucket = parts[0]
                key = parts[1] if len(parts) > 1 else ''
            else:
                key = s3_path
        else:
            key = s3_path
        
        # Use default bucket if none specified
        if not bucket:
            bucket = self.default_bucket
        
        try:
            logger.info(f"Downloading file from S3: s3://{bucket}/{key}")
            response = self.s3_client.get_object(Bucket=bucket, Key=key)
            content = response['Body'].read()
            logger.info(f"Successfully downloaded {len(content)} bytes from S3")
            return content
        except ClientError as e:
            error_code = e.response.get('Error', {}).get('Code', 'Unknown')
            if error_code == 'NoSuchKey':
                logger.warning(f"File not found in S3: s3://{bucket}/{key}")
            else:
                logger.error(f"Error downloading from S3: {str(e)}")
            return None
        except NoCredentialsError:
            logger.error("AWS credentials not found or invalid")
            return None
        except Exception as e:
            logger.error(f"Unexpected error downloading from S3: {str(e)}")
            return None
    
    def upload_file(self, file_content: bytes, key: str, bucket: Optional[str] = None, 
                   content_type: str = 'application/octet-stream') -> bool:
        """
        Upload a file to S3.
        
        Args:
            file_content: File content as bytes
            key: S3 object key/path
            bucket: Optional bucket name (defaults to settings bucket)
            content_type: MIME type of the file
            
        Returns:
            True if upload successful, False otherwise
        """
        if not bucket:
            bucket = self.default_bucket
        
        try:
            logger.info(f"Uploading file to S3: s3://{bucket}/{key}")
            self.s3_client.put_object(
                Bucket=bucket,
                Key=key,
                Body=file_content,
                ContentType=content_type
            )
            logger.info(f"Successfully uploaded {len(file_content)} bytes to S3")
            return True
        except ClientError as e:
            logger.error(f"Error uploading to S3: {str(e)}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error uploading to S3: {str(e)}")
            return False
    
    def file_exists(self, key: str, bucket: Optional[str] = None) -> bool:
        """
        Check if a file exists in S3.
        
        Args:
            key: S3 object key/path
            bucket: Optional bucket name (defaults to settings bucket)
            
        Returns:
            True if file exists, False otherwise
        """
        if not bucket:
            bucket = self.default_bucket
        
        try:
            self.s3_client.head_object(Bucket=bucket, Key=key)
            return True
        except ClientError:
            return False


# Singleton instance
_s3_service_instance: Optional[S3Service] = None


def get_s3_service() -> S3Service:
    """
    Get or create the singleton S3Service instance.
    
    Returns:
        S3Service instance
    """
    global _s3_service_instance
    if _s3_service_instance is None:
        _s3_service_instance = S3Service()
    return _s3_service_instance
