"""
Data ingestion pipeline for fetching ticket-related health assessment data.
Retrieves all relevant data from the database based on ticket number.
"""

import logging
from typing import Any, Dict, List, Optional

import pandas as pd
import psycopg2
from psycopg2.extras import RealDictCursor

from backend.config.settings import settings
from backend.core.agents.summary_store import get_summary_store
from backend.core.services.s3_service import S3Service

logger = logging.getLogger(__name__)

# Required CPET labels
REQUIRED_CPET_LABELS = ("INTERPRETATION", "AEROBIC FITNESS", "EKG SUMMARY")


class DataIngestionPipeline:
    """Pipeline for ingesting all ticket-related health assessment data."""

    def __init__(self, schema: str = None):
        """
        Initialize the data ingestion pipeline.

        Args:
            schema: Database schema to use (defaults to settings)
        """
        self.schema = schema or settings.database.db_schema
        self.conn_params = settings.database.psycopg2_connection_params
        self.s3_service = S3Service()

    def get_connection(self):
        """Get a database connection."""
        return psycopg2.connect(**self.conn_params)

    def fetch_dataframe(self, conn, sql: str, params: tuple = None) -> pd.DataFrame:
        """
        Execute SQL query and return results as DataFrame.

        Args:
            conn: Database connection
            sql: SQL query string
            params: Query parameters

        Returns:
            DataFrame with query results
        """
        with conn.cursor() as cur:
            cur.execute(sql, params or ())
            colnames = [desc[0] for desc in cur.description]
            rows = cur.fetchall()
        return pd.DataFrame(rows, columns=colnames)

    def fetch_dict(self, conn, sql: str, params: tuple = None) -> List[Dict[str, Any]]:
        """
        Execute SQL query and return results as list of dictionaries.

        Args:
            conn: Database connection
            sql: SQL query string
            params: Query parameters

        Returns:
            List of dictionaries with query results
        """
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params or ())
            return [dict(row) for row in cur.fetchall()]

    def validate_ticket_exists(self, ticket_number: int) -> bool:
        """
        Check if a ticket exists in the database.

        Args:
            ticket_number: Ticket number to validate

        Returns:
            True if ticket exists, False otherwise
        """
        logger.info(f"Validating ticket {ticket_number}...")

        s = self.schema
        sql = f"""
            SELECT ticket_number
            FROM {s}.tickets
            WHERE ticket_number = %s
            LIMIT 1;
        """

        try:
            with self.get_connection() as conn:
                df = self.fetch_dataframe(conn, sql, (ticket_number,))
                exists = not df.empty

            if exists:
                logger.info(f"✅ Ticket {ticket_number} exists")
            else:
                logger.warning(f"⚠️  Ticket {ticket_number} does not exist")

            return exists
        except Exception as e:
            logger.error(f"❌ Error validating ticket {ticket_number}: {e}")
            return False

    def fetch_vitals(self, conn, ticket_number: int) -> Optional[Dict[str, Any]]:
        """Fetch vitals data for a ticket."""
        s = self.schema
        sql = f"SELECT * FROM {s}.vitals WHERE ticket_number = %s ORDER BY 1"

        logger.info(f"[vitals] Fetching data for ticket {ticket_number}...")
        results = self.fetch_dict(conn, sql, (ticket_number,))

        if results:
            logger.info(f"[vitals] Found {len(results)} row(s)")
            return results[0] if len(results) == 1 else results

        logger.warning(f"[vitals] No data found for ticket {ticket_number}")
        return None

    def fetch_xray(self, conn, ticket_number: int) -> Optional[Dict[str, Any]]:
        """Fetch X-ray data for a ticket."""
        s = self.schema
        sql = f"SELECT * FROM {s}.xray WHERE ticket_number = %s ORDER BY 1"

        logger.info(f"[xray] Fetching data for ticket {ticket_number}...")
        results = self.fetch_dict(conn, sql, (ticket_number,))

        if results:
            logger.info(f"[xray] Found {len(results)} row(s)")
            return results[0] if len(results) == 1 else results

        logger.warning(f"[xray] No data found for ticket {ticket_number}")
        return None

    def fetch_ultrasound(self, conn, ticket_number: int) -> Optional[Dict[str, Any]]:
        """Fetch ultrasound data with descriptions for a ticket."""
        s = self.schema

        # First get ultrasound main data
        us_sql = f"SELECT * FROM {s}.ultrasound WHERE ticket_number = %s ORDER BY 1"
        logger.info(f"[ultrasound] Fetching data for ticket {ticket_number}...")
        ultrasound_data = self.fetch_dict(conn, us_sql, (ticket_number,))

        if not ultrasound_data:
            logger.warning(f"[ultrasound] No data found for ticket {ticket_number}")
            return None

        # Get ultrasound IDs
        ultrasound_ids = [us["id"] for us in ultrasound_data]

        # Fetch descriptions
        if ultrasound_ids:
            placeholders = ",".join(["%s"] * len(ultrasound_ids))
            desc_sql = f"""
                SELECT * FROM {s}.ultrasound_description
                WHERE ultrasound_id IN ({placeholders})
                ORDER BY 1
            """
            descriptions = self.fetch_dict(conn, desc_sql, tuple(ultrasound_ids))
            logger.info(f"[ultrasound] Found {len(descriptions)} description(s)")

            return {
                "ultrasound": (
                    ultrasound_data[0] if len(ultrasound_data) == 1 else ultrasound_data
                ),
                "descriptions": descriptions,
            }

        return {
            "ultrasound": (
                ultrasound_data[0] if len(ultrasound_data) == 1 else ultrasound_data
            )
        }

    def fetch_peplan(self, conn, ticket_number: int) -> Optional[List[Dict[str, Any]]]:
        """Fetch physical examination plan data for a ticket."""
        s = self.schema
        sql = (
            f"SELECT * FROM {s}.peplan_description WHERE ticket_number = %s ORDER BY 1"
        )

        logger.info(f"[peplan] Fetching data for ticket {ticket_number}...")
        results = self.fetch_dict(conn, sql, (ticket_number,))

        if results:
            logger.info(f"[peplan] Found {len(results)} row(s)")
            return results

        logger.warning(f"[peplan] No data found for ticket {ticket_number}")
        return None

    def fetch_cpet_summary(self, conn, ticket_number: int) -> Optional[Dict[str, Any]]:
        """Fetch CPET summary data (sum6000) for a ticket."""
        s = self.schema
        sql = f"""
            SELECT *
            FROM {s}.sum6000
            WHERE ticket_number = %s
              AND UPPER(label) = ANY(%s)
            ORDER BY label, 1
        """

        upper_labels = [lab.upper() for lab in REQUIRED_CPET_LABELS]
        logger.info(f"[cpet_summary] Fetching data for ticket {ticket_number}...")
        results = self.fetch_dict(conn, sql, (ticket_number, upper_labels))

        if results:
            logger.info(f"[cpet_summary] Found {len(results)} row(s)")
            # Organize by label
            organized = {}
            for row in results:
                label = row.get("label", "").upper()
                organized[label] = row
            return organized

        logger.warning(f"[cpet_summary] No data found for ticket {ticket_number}")
        return None

    def fetch_documents(
        self, conn, ticket_number: int
    ) -> Optional[List[Dict[str, Any]]]:
        """
        Fetch lab documents for a ticket and their content from S3.
        Limited to maximum 2 PDFs for OpenAI processing.

        Returns a list of documents with metadata and PDF content stored in summary_store.
        """
        s = self.schema
        sql = f"""
            SELECT *
            FROM {s}.documents
            WHERE ticket_number = %s
              AND document_name ILIKE '%%lab%%'
            ORDER BY created_at DESC LIMIT 2
        """

        logger.info(f"[documents] Fetching data for ticket {ticket_number}...")
        results = self.fetch_dict(conn, sql, (ticket_number,))

        if results:
            logger.info(f"[documents] Found {len(results)} row(s)")
            processed_docs = []

            store = get_summary_store()

            for doc in results:
                # Construct the S3 path with prefix
                s3_path = None
                if "path" in doc and doc["path"]:
                    s3_path = f"vasana-frontline-share/{doc['path'].lstrip('/')}"

                if s3_path:
                    try:
                        # Fetch PDF content from S3
                        pdf_content = self.s3_service.get_file_from_url(s3_path)
                        if pdf_content:
                            # Store the raw PDF content
                            content_ref = store.store(
                                pdf_content,
                                prefix=f"pdf_{doc.get('document_name', 'doc')}",
                            )

                            # Create document metadata for supervisor
                            doc["content_ref"] = content_ref
                            doc["content_type"] = "application/pdf"
                            doc["status"] = "pending_analysis"
                            logger.info(
                                f"[documents] Successfully stored PDF content with ref: {content_ref}"
                            )
                        else:
                            logger.warning(
                                f"[documents] Could not fetch PDF content for {s3_path}"
                            )
                            doc["status"] = "no_content"
                    except Exception as e:
                        logger.error(
                            f"[documents] Error fetching PDF from S3: {str(e)}"
                        )
                        doc["error"] = f"Failed to fetch PDF: {str(e)}"
                        doc["status"] = "error"

                # Update the path in the document metadata
                doc["path"] = s3_path
                processed_docs.append(
                    {
                        "content_ref": content_ref,
                        "content_type": "application/pdf",
                        "file_name": doc["document_name"],
                    }
                )

            return processed_docs

        logger.warning(f"[documents] No data found for ticket {ticket_number}")
        return None

    def ingest_ticket_data(
        self, ticket_number: int, fields: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        Ingest all data for a given ticket number.

        Args:
            ticket_number: Ticket number to fetch data for
            fields: Optional list of data categories to fetch.
                - None or [] → fetch all categories
                - ["vitals", "xray"] → fetch only these fields

        Returns:
            Dictionary containing all fetched data organized by category

        Raises:
            ValueError: If ticket doesn't exist or is invalid
            Exception: If data fetching fails
        """
        logger.info(f"🚀 Starting data ingestion for ticket {ticket_number}")

        # Validate ticket exists
        if not self.validate_ticket_exists(ticket_number):
            raise ValueError(f"Ticket {ticket_number} does not exist in the database.")

        # Normalize fields
        fields = fields or []
        fetch_all = not fields  # True when None or empty list

        field_mapping = {
            "vitals": self.fetch_vitals,
            "xray": self.fetch_xray,
            "ultrasound": self.fetch_ultrasound,
            "peplan": self.fetch_peplan,
            "cpet_summary": self.fetch_cpet_summary,
            "lab_reports": self.fetch_documents,
        }
        try:
            with self.get_connection() as conn:
                conn.set_session(readonly=True, autocommit=True)

                # Fetch all data including lab report documents
                # Note: Document PDF processing is now handled by the lab_report_worker agent
                data = {"ticket_number": ticket_number}

                # Determine which fields to fetch
                categories_to_fetch = (
                    list(field_mapping.keys()) if fetch_all else fields
                )

                for field in categories_to_fetch:
                    fetcher = field_mapping.get(field)

                    if not fetcher:
                        logger.warning(f"⚠️ Unknown field skipped: {field}")
                        continue

                    logger.info(f"📥 Fetching {field} for ticket {ticket_number}")
                    data[field] = fetcher(conn, ticket_number)

            logger.info(f"✅ Data ingestion complete for ticket {ticket_number}")
            return data

        except Exception:
            logger.exception(
                f"❌ Error during data ingestion for ticket {ticket_number}"
            )
            raise

    def fetch_vasana_type(self, conn, user_id: int) -> Optional[str]:
        """
        Fetch the Vasana type for a given user ID.

        Args:
            conn: Database connection
            user_id: User ID to fetch Vasana type for

        Returns:
            Vasana type as a string, or None if not found
        """
        s = self.schema
        sql = f"""
            SELECT result
            FROM {s}.user_assessment_results
            WHERE user_id = %s and assessment_id = 1
            LIMIT 1;
        """

        logger.info(f"[vasana_type] Fetching Vasana type for user ID {user_id}...")
        results = self.fetch_dict(conn, sql, (user_id,))
        if results:
            vasana_type = results[0].get("result")
            logger.info(f"[vasana_type] Found Vasana type: {vasana_type}")
            return vasana_type

        logger.warning(f"[vasana_type] No Vasana type found for user ID {user_id}")
        return None


# Convenience function for quick data retrieval
def fetch_ticket_data(
    ticket_number: int, fields: Optional[List[str]] = None, schema: str = None
) -> Dict[str, Any]:
    """
    Convenience function to fetch all data for a ticket.

    Args:
        ticket_number: Ticket number to fetch
        fields: List of fields to fetch (None or [] → fetch all).
        schema: Optional database schema (defaults to settings)

    Returns:
        Dictionary containing ticket_number and requested field data.
    """
    pipeline = DataIngestionPipeline(schema=schema)
    return pipeline.ingest_ticket_data(ticket_number, fields=fields)


def fetch_vasana_type(user_id: int, schema: str = None) -> Optional[str]:
    """
    Convenience function to fetch Vasana type for a user.

    Args:
        user_id: User ID to fetch Vasana type for
        schema: Optional database schema (defaults to settings)

    Returns:
        Vasana type as a string, or None if not found
    """
    pipeline = DataIngestionPipeline(schema=schema)
    try:
        with pipeline.get_connection() as conn:
            return pipeline.fetch_vasana_type(conn, user_id)
    except Exception as e:
        logger.error(f"❌ Error fetching Vasana type for user ID {user_id}: {e}")
        return None
