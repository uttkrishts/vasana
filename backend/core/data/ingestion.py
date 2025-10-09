"""
Data ingestion pipeline for fetching ticket-related health assessment data.
Retrieves all relevant data from the database based on ticket number.
"""

import logging
from typing import Dict, Any, List, Optional
import pandas as pd
import psycopg2
from psycopg2.extras import RealDictCursor
from backend.config.settings import settings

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
        Check if a ticket exists with all required data.
        
        Args:
            ticket_number: Ticket number to validate
            
        Returns:
            True if ticket has all required data, False otherwise
        """
        logger.info(f"Validating ticket {ticket_number}...")
        
        s = self.schema
        sql = f"""
            SELECT t.ticket_number
            FROM {s}.tickets t
            JOIN {s}.vitals v ON v.ticket_number = t.ticket_number
            JOIN {s}.xray xr ON xr.ticket_number = t.ticket_number
            JOIN {s}.ultrasound u ON u.ticket_number = t.ticket_number
            JOIN {s}.peplan_description pp ON pp.ticket_number = t.ticket_number
            JOIN {s}.documents d ON d.ticket_number = t.ticket_number 
                AND d.document_name ILIKE '%%lab%%'
            WHERE t.ticket_number = %s
              AND EXISTS (
                    SELECT 1 FROM {s}.ultrasound_description ud
                    WHERE ud.ultrasound_id = u.id
                  )
              AND EXISTS (
                    SELECT 1 FROM {s}.sum6000 s6
                    WHERE s6.ticket_number = t.ticket_number 
                    AND s6.label = ANY(%s)
                  )
            LIMIT 1;
        """
        
        try:
            with self.get_connection() as conn:
                df = self.fetch_dataframe(conn, sql, (ticket_number, list(REQUIRED_CPET_LABELS)))
                exists = not df.empty
                
            if exists:
                logger.info(f"✅ Ticket {ticket_number} validated successfully")
            else:
                logger.warning(f"⚠️  Ticket {ticket_number} does not have all required data")
                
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
                "ultrasound": ultrasound_data[0] if len(ultrasound_data) == 1 else ultrasound_data,
                "descriptions": descriptions
            }
        
        return {"ultrasound": ultrasound_data[0] if len(ultrasound_data) == 1 else ultrasound_data}
    
    def fetch_peplan(self, conn, ticket_number: int) -> Optional[List[Dict[str, Any]]]:
        """Fetch physical examination plan data for a ticket."""
        s = self.schema
        sql = f"SELECT * FROM {s}.peplan_description WHERE ticket_number = %s ORDER BY 1"
        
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
    
    def fetch_documents(self, conn, ticket_number: int) -> Optional[List[Dict[str, Any]]]:
        """Fetch lab documents for a ticket."""
        s = self.schema
        sql = f"""
            SELECT *
            FROM {s}.documents
            WHERE ticket_number = %s
              AND document_name ILIKE '%%lab%%'
            ORDER BY 1
        """
        
        logger.info(f"[documents] Fetching data for ticket {ticket_number}...")
        results = self.fetch_dict(conn, sql, (ticket_number,))
        
        if results:
            logger.info(f"[documents] Found {len(results)} row(s)")
            return results
        
        logger.warning(f"[documents] No data found for ticket {ticket_number}")
        return None
    
    def ingest_ticket_data(self, ticket_number: int) -> Dict[str, Any]:
        """
        Ingest all data for a given ticket number.
        
        Args:
            ticket_number: Ticket number to fetch data for
            
        Returns:
            Dictionary containing all fetched data organized by category
            
        Raises:
            ValueError: If ticket doesn't exist or is invalid
            Exception: If data fetching fails
        """
        logger.info(f"🚀 Starting data ingestion for ticket {ticket_number}")
        
        # Validate ticket first
        if not self.validate_ticket_exists(ticket_number):
            raise ValueError(
                f"Ticket {ticket_number} does not exist or is missing required data. "
                "Required: vitals, xray, ultrasound, ultrasound_description, peplan, "
                "CPET summary (INTERPRETATION, AEROBIC FITNESS, EKG SUMMARY), and lab documents."
            )
        
        try:
            with self.get_connection() as conn:
                conn.set_session(readonly=True, autocommit=True)
                
                # Fetch all data
                data = {
                    "ticket_number": ticket_number,
                    "vitals": self.fetch_vitals(conn, ticket_number),
                    "xray": self.fetch_xray(conn, ticket_number),
                    "ultrasound": self.fetch_ultrasound(conn, ticket_number),
                    "peplan": self.fetch_peplan(conn, ticket_number),
                    "cpet_summary": self.fetch_cpet_summary(conn, ticket_number),
                    "documents": self.fetch_documents(conn, ticket_number),
                }
                
            logger.info(f"✅ Data ingestion complete for ticket {ticket_number}")
            return data
            
        except Exception as e:
            logger.exception(f"❌ Error during data ingestion for ticket {ticket_number}")
            raise


# Convenience function for quick data retrieval
def fetch_ticket_data(ticket_number: int, schema: str = None) -> Dict[str, Any]:
    """
    Convenience function to fetch all data for a ticket.
    
    Args:
        ticket_number: Ticket number to fetch
        schema: Optional database schema (defaults to settings)
        
    Returns:
        Dictionary with all ticket data
    """
    pipeline = DataIngestionPipeline(schema=schema)
    return pipeline.ingest_ticket_data(ticket_number)
