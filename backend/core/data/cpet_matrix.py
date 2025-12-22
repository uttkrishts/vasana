"""
CPET Matrix generation from database sum tables.
Builds a structured CPET metrics matrix by resolving database placeholders.
"""

import logging
from typing import Any, Dict

import pandas as pd
from sqlalchemy import create_engine

from backend.config.settings import settings

logger = logging.getLogger(__name__)


# CPET Metrics Template with database placeholders
CPET_TEMPLATE = pd.DataFrame(
    [
        [
            "RER",
            ">1.2",
            "__SUM3000_1060_v2__",
            "__SUM3000_1060_v3__",
            "__SUM3000_1060_v4__",
            "__SUM3000_1060_v5__",
            "__SUM3000_1060_v6__",
            "-",
        ],
        [
            "Work (watts)",
            "__SUM3000_1073_v1__",
            "-",
            "__SUM3000_1073_v3__",
            "__SUM3000_1073_v4__",
            "__SUM3000_1073_v5__",
            "",
            "__SUM3000_1073_v9__",
        ],
        ["Watts/kg", "3 - 3.5", "-", "", "", "-", "", "-"],
        [
            "METS",
            "__SUM3000_1101_v1__",
            "__SUM3000_1101_v2__",
            "__SUM3000_1101_v3__",
            "__SUM3000_1101_v4__",
            "__SUM3000_1101_v5__",
            "__SUM3000_1101_v6__",
            "__SUM3000_1101_v8__",
        ],
        [
            "VO2 L/min",
            "__SUM3000_3190_v1__",
            "__SUM3000_3190_v2__",
            "__SUM3000_3190_v3__",
            "__SUM3000_3190_v4__",
            "__SUM3000_3190_v5__",
            "__SUM3000_3190_v6__",
            "__SUM3000_3190_v8__",
        ],
        [
            "VO2 mL/kg/min",
            "__SUM3000_3059_v1__",
            "__SUM3000_3059_v2__",
            "__SUM3000_3059_v3__",
            "__SUM3000_3059_v4__",
            "",
            "__SUM3000_3059_v6__",
            "__SUM3000_3059_v8__",
        ],
        [
            "VO2 ml/kg Lean Mass",
            "-",
            "__SUM3000_3056_v2__",
            "__SUM3000_3056_v3__",
            "__SUM3000_3056_v4__",
            "__SUM3000_3056_v5__",
            "__SUM3000_3056_v6__",
            "-",
        ],
        [
            "HR (bpm)",
            "__SUM3000_3068_v1__",
            "__SUM3000_3068_v2__",
            "__SUM3000_3068_v3__",
            "__SUM3000_3068_v4__",
            "__SUM3000_3068_v5__",
            "__SUM3000_3068_v6__",
            "__SUM3000_3068_v9__",
        ],
        [
            "O2-Pulse (ml/beat)",
            "__SUM3000_1067_v1__",
            "__SUM3000_1067_v2__",
            "__SUM3000_1067_v3__",
            "__SUM3000_1067_v4__",
            "",
            "__SUM3000_1067_v6__",
            "__SUM3000_1067_v8__",
        ],
        [
            "Systolic",
            "<220",
            "__SUM3000_3037_v2__",
            "__SUM3000_3037_v3__",
            "__SUM3000_3037_v4__",
            "__SUM3000_3037_v5__",
            "__SUM3000_3037_v6__",
            "-",
        ],
        [
            "Diastolic",
            "<90",
            "__SUM3000_3038_v2__",
            "__SUM3000_3038_v3__",
            "__SUM3000_3038_v4__",
            "__SUM3000_3038_v5__",
            "__SUM3000_3038_v6__",
            "-",
        ],
        [
            "Breathing Reserve%",
            "15-30%",
            "__SUM3000_1115_v2__",
            "__SUM3000_1115_v3__",
            "__SUM3000_1115_v4__",
            "__SUM3000_1115_v5__",
            "__SUM3000_1115_v6__",
            "-",
        ],
        [
            "Vt/FEV1%",
            "60-80%",
            "__SUM3000_3198_v2__",
            "__SUM3000_3198_v3__",
            "__SUM3000_3198_v4__",
            "__SUM3000_3198_v5__",
            "__SUM3000_3198_v6__",
            "-",
        ],
        [
            "VE L/min",
            "__SUM3000_3032_v1__",
            "__SUM3000_3032_v2__",
            "__SUM3000_3032_v3__",
            "__SUM3000_3032_v4__",
            "__SUM3000_3032_v5__",
            "__SUM3000_3032_v6__",
            "__SUM3000_3032_v8__",
        ],
    ],
    columns=[
        "Metrics",
        "Pred. Max",
        "Rest",
        "VT1",
        "VT2",
        "VO2Max",
        "WorkMax",
        "%/Pred",
    ],
)


class CPETMatrixBuilder:
    """Builder for CPET matrix from database sum tables."""

    def __init__(self):
        """Initialize the CPET matrix builder with database engine."""
        self.engine = create_engine(settings.database.connection_string)

    def load_ticket_sum_data(self, ticket_number: int) -> Dict[str, pd.DataFrame]:
        """
        Load all SUM table data for a ticket.

        Args:
            ticket_number: Ticket number to load data for

        Returns:
            Dictionary mapping table names to DataFrames indexed by row_id
        """
        logger.info(f"Loading SUM table data for ticket {ticket_number}...")

        data = {}
        sum_tables = ["SUM0000", "SUM3000", "SUM4000"]

        with self.engine.connect() as conn:
            for table in sum_tables:
                try:
                    query = (
                        f"SELECT * FROM {table} WHERE ticket_number = {ticket_number}"
                    )
                    df = pd.read_sql(query, conn)

                    if not df.empty and "row_id" in df.columns:
                        data[table] = df.set_index("row_id")
                        logger.info(f"  ✓ Loaded {len(df)} rows from {table}")
                    else:
                        data[table] = pd.DataFrame()
                        logger.warning(f"  ⚠ No data found in {table}")

                except Exception as e:
                    logger.error(f"  ✗ Error loading {table}: {e}")
                    data[table] = pd.DataFrame()

        return data

    def resolve_placeholder(
        self, placeholder: Any, data: Dict[str, pd.DataFrame]
    ) -> Any:
        """
        Resolve a database placeholder to its actual value.

        Placeholder format: __TABLE_ROWID_COLUMN__
        Example: __SUM3000_1060_v2__

        Args:
            placeholder: The placeholder string or value
            data: Dictionary of DataFrames with sum table data

        Returns:
            Resolved value or original placeholder if not resolvable
        """
        # Only process string placeholders with correct format
        if not (
            isinstance(placeholder, str)
            and placeholder.startswith("__")
            and placeholder.endswith("__")
        ):
            return placeholder

        # Parse placeholder
        parts = placeholder.strip("_").split("_")
        if len(parts) != 3:
            return placeholder

        table, row_id_str, col = parts

        try:
            row_id = int(row_id_str)
        except ValueError:
            return placeholder

        # Get the dataframe for this table
        df = data.get(table)
        if df is None or df.empty:
            logger.debug(f"Table {table} not found or empty")
            return None

        # Check if row exists
        if row_id not in df.index:
            logger.debug(f"Row {row_id} not found in {table}")
            return None

        # Check if column exists
        if col not in df.columns:
            logger.debug(f"Column {col} not found in {table}")
            return None

        # Return the value
        value = df.loc[row_id, col]
        return value if pd.notna(value) else None

    def build_matrix(self, ticket_number: int) -> pd.DataFrame:
        """
        Build the complete CPET matrix for a ticket.

        Args:
            ticket_number: Ticket number to build matrix for

        Returns:
            DataFrame with resolved CPET metrics
        """
        logger.info(f"Building CPET matrix for ticket {ticket_number}...")

        # Load all sum table data
        data = self.load_ticket_sum_data(ticket_number)

        # Copy template
        matrix = CPET_TEMPLATE.copy()

        # Resolve all placeholders
        for row_idx in matrix.index:
            for col_name in matrix.columns:
                original_value = matrix.at[row_idx, col_name]
                resolved_value = self.resolve_placeholder(original_value, data)
                matrix.at[row_idx, col_name] = resolved_value

        logger.info(f"✅ CPET matrix built successfully for ticket {ticket_number}")
        return matrix

    def build_matrix_json(self, ticket_number: int) -> list:
        """
        Build CPET matrix and return as JSON-serializable list of records.

        Args:
            ticket_number: Ticket number to build matrix for

        Returns:
            List of dictionaries representing the matrix
        """
        matrix = self.build_matrix(ticket_number)
        return matrix.to_dict(orient="records")

    def build_matrix_dict(self, ticket_number: int) -> Dict[str, Any]:
        """
        Build CPET matrix and return as a nested dictionary.

        Args:
            ticket_number: Ticket number to build matrix for

        Returns:
            Dictionary with metrics as keys
        """
        matrix = self.build_matrix(ticket_number)
        result = {}

        for _, row in matrix.iterrows():
            metric_name = row["Metrics"]
            result[metric_name] = {
                "pred_max": row["Pred. Max"],
                "rest": row["Rest"],
                "vt1": row["VT1"],
                "vt2": row["VT2"],
                "vo2max": row["VO2Max"],
                "workmax": row["WorkMax"],
                "percent_pred": row["%/Pred"],
            }

        return result


# Convenience function
def build_cpet_matrix(ticket_number: int, format: str = "dataframe") -> Any:
    """
    Build CPET matrix for a ticket number.

    Args:
        ticket_number: Ticket number
        format: Output format - 'dataframe', 'json', or 'dict'

    Returns:
        CPET matrix in requested format
    """
    builder = CPETMatrixBuilder()

    if format == "json":
        return builder.build_matrix_json(ticket_number)
    elif format == "dict":
        return builder.build_matrix_dict(ticket_number)
    else:
        return builder.build_matrix(ticket_number)
