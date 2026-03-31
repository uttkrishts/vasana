"""
Data ingestion pipeline for fetching ticket-related health assessment data.
Retrieves all relevant data from the database based on ticket number.
"""

import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import psycopg2

from backend.config.settings import settings
from backend.core.agents.summary_store import get_summary_store
from backend.core.database.query_builder import create_query_builder
from backend.core.services.s3_service import S3Service
from backend.core.utils.database import fetch_dict, fetch_one_dict

logger = logging.getLogger(__name__)

# Required CPET labels
REQUIRED_CPET_LABELS = ("INTERPRETATION", "AEROBIC FITNESS", "EKG SUMMARY")


@dataclass(frozen=True)
class TicketContext:
    ticket_number: int
    user_id: int


class DataIngestionPipeline:
    """Pipeline for ingesting all ticket-related health assessment data."""

    _ticket_context_cache: Dict[int, TicketContext] = {}
    _user_data_cache: Dict[int, Dict[str, Any]] = {}

    def __init__(self, schema: str = None):
        """
        Initialize the data ingestion pipeline.
        Args:
            schema: Database schema to use (defaults to settings)
        """
        self.schema = schema or settings.database.db_schema
        self.conn_params = settings.database.psycopg2_connection_params
        self.s3_service = S3Service()

    def _get_qb(self):
        """Get a fresh query builder instance."""
        return create_query_builder(schema=self.schema)

    def get_connection(self):
        """Get a database connection."""
        return psycopg2.connect(**self.conn_params)

    def fetch_ticket_context(self, conn, ticket_number: int) -> TicketContext:
        # ---- CACHE CHECK ----
        cached = self._ticket_context_cache.get(ticket_number)
        if cached:
            logger.debug(f"[cache] TicketContext fetched for ticket {ticket_number}")
            return cached

        logger.debug(f"[cache] TicketContext created for ticket {ticket_number}")

        # Build query using local query builder
        sql, params = (
            self._get_qb()
            .table("tickets")
            .select("ticket_number", "user_id")
            .where("ticket_number = %s", ticket_number)
            .limit(1)
            .build_select()
        )

        row = fetch_one_dict(conn, sql, params)
        if not row:
            raise ValueError(f"Ticket {ticket_number} does not exist")

        ctx = TicketContext(
            ticket_number=row["ticket_number"],
            user_id=row["user_id"],
        )

        # ---- STORE IN CACHE ----
        self._ticket_context_cache[ticket_number] = ctx
        return ctx

    def fetch_vitals(self, conn, ticket_number: int) -> Optional[Dict[str, Any]]:
        """Fetch vitals data for a ticket."""
        logger.info(f"[vitals] Fetching data for ticket {ticket_number}...")

        sql, params = (
            self._get_qb()
            .table("vitals")
            .select("*")
            .where("ticket_number = %s", ticket_number)
            .order_by("1")
            .build_select()
        )

        results = fetch_dict(conn, sql, params)

        if results:
            logger.info(f"[vitals] Found {len(results)} row(s)")
            return results[0] if len(results) == 1 else results

        logger.warning(f"[vitals] No data found for ticket {ticket_number}")
        return None

    def fetch_xray(self, conn, ticket_number: int) -> Optional[Dict[str, Any]]:
        """Fetch X-ray data for a ticket."""
        logger.info(f"[xray] Fetching data for ticket {ticket_number}...")

        sql, params = (
            self._get_qb()
            .table("xray")
            .select("*")
            .where("ticket_number = %s", ticket_number)
            .order_by("1")
            .build_select()
        )

        results = fetch_dict(conn, sql, params)

        if results:
            logger.info(f"[xray] Found {len(results)} row(s)")
            return results[0] if len(results) == 1 else results

        logger.warning(f"[xray] No data found for ticket {ticket_number}")
        return None

    def fetch_ultrasound(self, conn, ticket_number: int) -> Optional[Dict[str, Any]]:
        """Fetch ultrasound data with descriptions for a ticket."""
        logger.info(f"[ultrasound] Fetching data for ticket {ticket_number}...")

        # First get ultrasound main data
        us_sql, us_params = (
            self._get_qb()
            .table("ultrasound")
            .select("*")
            .where("ticket_number = %s", ticket_number)
            .order_by("1")
            .build_select()
        )
        ultrasound_data = fetch_dict(conn, us_sql, us_params)

        if not ultrasound_data:
            logger.warning(f"[ultrasound] No data found for ticket {ticket_number}")
            return None

        # Get ultrasound IDs
        ultrasound_ids = [us["id"] for us in ultrasound_data]

        # Fetch descriptions
        if ultrasound_ids:
            desc_sql, desc_params = (
                self._get_qb()
                .table("ultrasound_description")
                .select("*")
                .where_in("ultrasound_id", ultrasound_ids)
                .order_by("1")
                .build_select()
            )
            descriptions = fetch_dict(conn, desc_sql, desc_params)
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
        logger.info(f"[peplan] Fetching data for ticket {ticket_number}...")

        sql, params = (
            self._get_qb()
            .table("peplan_description")
            .select("*")
            .where("ticket_number = %s", ticket_number)
            .order_by("1")
            .build_select()
        )

        results = fetch_dict(conn, sql, params)

        if results:
            logger.info(f"[peplan] Found {len(results)} row(s)")
            return results

        logger.warning(f"[peplan] No data found for ticket {ticket_number}")
        return None

    def fetch_cpet_summary(self, conn, ticket_number: int) -> Optional[Dict[str, Any]]:
        """Fetch CPET summary data (sum6000) for a ticket."""
        logger.info(f"[cpet_summary] Fetching data for ticket {ticket_number}...")

        upper_labels = [lab.upper() for lab in REQUIRED_CPET_LABELS]

        sql, params = (
            self._get_qb()
            .table("sum6000")
            .select("*")
            .where("ticket_number = %s", ticket_number)
            .where("UPPER(label) = ANY(%s)", upper_labels)
            .order_by("label", "1")
            .build_select()
        )

        results = fetch_dict(conn, sql, params)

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
        logger.info(f"[documents] Fetching data for ticket {ticket_number}...")

        sql, params = (
            self._get_qb()
            .table("documents")
            .select("*")
            .where("ticket_number = %s", ticket_number)
            .where("document_name ILIKE %s", "%lab%")
            .order_by("created_at DESC")
            .limit(2)
            .build_select()
        )

        results = fetch_dict(conn, sql, params)

        if results:
            logger.info(f"[documents] Found {len(results)} row(s)")
            processed_docs = []

            store = get_summary_store()

            for doc in results:
                # Construct the S3 path with prefix
                s3_path = None
                content_ref = None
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

                # Only add documents that have a valid content reference
                if content_ref:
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

    def fetch_hpa_results(self, conn, user_id: int):
        logger.info(f"[HPA] Fetching HPA results for user {user_id}")

        sql, params = (
            self._get_qb()
            .table("user_assessment_results")
            .select("assessment_id", "result")
            .distinct(on=["assessment_id"])
            .where("user_id = %s", user_id)
            .where("assessment_id BETWEEN %s AND %s", 3, 9)
            .where("completed_at IS NOT NULL")
            .order_by("assessment_id", "completed_at DESC")
            .build_select()
        )

        rows = fetch_dict(conn, sql, params)

        if rows:
            logger.info(f"[HPA] Found {len(rows)} assessment result(s)")
            return rows
        logger.warning(f"[HPA] No HPA results found for user {user_id}")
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

        fields = fields or []

        field_mapping: Dict[str, Tuple[str, Any]] = {
            "vitals": ("ticket", self.fetch_vitals),
            "xray": ("ticket", self.fetch_xray),
            "ultrasound": ("ticket", self.fetch_ultrasound),
            "peplan": ("ticket", self.fetch_peplan),
            "cpet_summary": ("ticket", self.fetch_cpet_summary),
            "lab_reports": ("ticket", self.fetch_documents),
            "hpa_results": ("user", self.fetch_hpa_results),
        }
        try:
            with self.get_connection() as conn:
                conn.set_session(readonly=True, autocommit=True)

                ctx = self.fetch_ticket_context(conn, ticket_number)

                data: Dict[str, Any] = {"ticket_number": ctx.ticket_number}

                to_fetch = field_mapping.keys() if not fields else fields

                for field in to_fetch:
                    if field not in field_mapping:
                        logger.warning(f"Unknown field skipped: {field}")
                        continue

                    id_type, fetcher = field_mapping[field]

                    if id_type == "ticket":
                        # ✅ Ticket-based: always fetch
                        data[field] = fetcher(conn, ctx.ticket_number)

                    else:
                        # ✅ User-based: fetch ONCE per user
                        if ctx.user_id not in self._user_data_cache:
                            logger.info(
                                f"[user-cache] fetching {field} for user {ctx.user_id}"
                            )
                            self._user_data_cache[ctx.user_id] = {}

                        if field not in self._user_data_cache[ctx.user_id]:
                            self._user_data_cache[ctx.user_id][field] = fetcher(
                                conn, ctx.user_id
                            )
                        else:
                            logger.info(
                                f"[user-cache] reusing {field} for user {ctx.user_id}"
                            )

                        data[field] = self._user_data_cache[ctx.user_id][field]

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
        logger.info(f"[vasana_type] Fetching Vasana type for user ID {user_id}...")

        sql, params = (
            self._get_qb()
            .table("user_assessment_results")
            .select("result")
            .where("user_id = %s", user_id)
            .where("assessment_id = %s", 1)
            .limit(1)
            .build_select()
        )

        result = fetch_one_dict(conn, sql, params)
        if result:
            vasana_type = result.get("result")
            logger.info(f"[vasana_type] Found Vasana type: {vasana_type}")
            return vasana_type

        logger.warning(f"[vasana_type] No Vasana type found for user ID {user_id}")
        return None


def _get_pipeline(schema: str = None) -> DataIngestionPipeline:
    """Get or create a reusable DataIngestionPipeline instance.

    The pipeline has instance-level caches for ticket context and user data
    that only work if the same instance is reused across calls.
    """
    if not hasattr(_get_pipeline, "_instance") or _get_pipeline._instance is None:
        _get_pipeline._instance = DataIngestionPipeline(schema=schema)
    return _get_pipeline._instance


def fetch_ticket_data(ticket_number: int, fields: Optional[List[str]] = None):
    """
    Convenience function to fetch all data for a ticket.
    Args:
        ticket_number: Ticket number to fetch
        fields: List of fields to fetch (None or [] → fetch all).
    Returns:
        Dictionary containing ticket_number and requested field data.
    """
    pipeline = _get_pipeline()
    return pipeline.ingest_ticket_data(ticket_number, fields)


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
