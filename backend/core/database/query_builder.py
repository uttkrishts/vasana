"""
SQL Query Builder for PostgreSQL.

This module provides a fluent interface for building SQL queries,
eliminating the need for repetitive raw SQL construction.
"""

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple, Union


class BaseQueryBuilder(ABC):
    """Abstract base class for SQL query builders."""

    def __init__(self, schema: str = None):
        """
        Initialize query builder.

        Args:
            schema: Database schema name
        """
        self.schema = schema
        self._table: Optional[str] = None
        self._columns: List[str] = []
        self._where_conditions: List[str] = []
        self._where_params: List[Any] = []
        self._order_by: List[str] = []
        self._limit_value: Optional[int] = None
        self._offset_value: Optional[int] = None
        self._distinct: bool = False
        self._distinct_on: Optional[List[str]] = None

    def table(self, table_name: str) -> "BaseQueryBuilder":
        """
        Set the table name.

        Args:
            table_name: Name of the table

        Returns:
            Self for method chaining
        """
        self._table = table_name
        return self

    def select(self, *columns: str) -> "BaseQueryBuilder":
        """
        Set columns to select.

        Args:
            columns: Column names to select (use "*" for all)

        Returns:
            Self for method chaining
        """
        self._columns = list(columns) if columns else ["*"]
        return self

    def where(
        self, condition: str, *params: Any, operator: str = "AND"
    ) -> "BaseQueryBuilder":
        """
        Add a WHERE condition.

        Args:
            condition: SQL condition with %s placeholders
            params: Parameters for the condition
            operator: Logical operator (AND/OR)

        Returns:
            Self for method chaining
        """
        if self._where_conditions:
            self._where_conditions.append(f" {operator} {condition}")
        else:
            self._where_conditions.append(condition)
        self._where_params.extend(params)
        return self

    def where_in(
        self, column: str, values: List[Any], operator: str = "AND"
    ) -> "BaseQueryBuilder":
        """
        Add a WHERE IN condition.

        Args:
            column: Column name
            values: List of values
            operator: Logical operator (AND/OR)

        Returns:
            Self for method chaining
        """
        if not values:
            return self

        placeholders = ", ".join(["%s"] * len(values))
        condition = f"{column} IN ({placeholders})"
        return self.where(condition, *values, operator=operator)

    def order_by(self, *columns: str) -> "BaseQueryBuilder":
        """
        Add ORDER BY clause.

        Args:
            columns: Column names with optional ASC/DESC

        Returns:
            Self for method chaining
        """
        self._order_by.extend(columns)
        return self

    def limit(self, limit: int) -> "BaseQueryBuilder":
        """
        Add LIMIT clause.

        Args:
            limit: Maximum number of rows

        Returns:
            Self for method chaining
        """
        self._limit_value = limit
        return self

    def offset(self, offset: int) -> "BaseQueryBuilder":
        """
        Add OFFSET clause.

        Args:
            offset: Number of rows to skip

        Returns:
            Self for method chaining
        """
        self._offset_value = offset
        return self

    def distinct(self, on: Optional[List[str]] = None) -> "BaseQueryBuilder":
        """
        Add DISTINCT or DISTINCT ON clause.

        Args:
            on: Optional list of columns for DISTINCT ON (PostgreSQL)

        Returns:
            Self for method chaining
        """
        self._distinct = True
        self._distinct_on = on
        return self

    def _get_table_name(self) -> str:
        """Get fully qualified table name with schema."""
        if not self._table:
            raise ValueError("Table name not set")

        if self.schema:
            return f"{self.schema}.{self._table}"
        return self._table

    @abstractmethod
    def build_select(self) -> Tuple[str, Tuple[Any, ...]]:
        """
        Build SELECT query.

        Returns:
            Tuple of (SQL query string, parameters tuple)
        """
        pass

    @abstractmethod
    def build_insert(self, data: Dict[str, Any]) -> Tuple[str, Tuple[Any, ...]]:
        """
        Build INSERT query.

        Args:
            data: Dictionary of column-value pairs

        Returns:
            Tuple of (SQL query string, parameters tuple)
        """
        pass

    @abstractmethod
    def build_update(self, data: Dict[str, Any]) -> Tuple[str, Tuple[Any, ...]]:
        """
        Build UPDATE query.

        Args:
            data: Dictionary of column-value pairs to update

        Returns:
            Tuple of (SQL query string, parameters tuple)
        """
        pass

    @abstractmethod
    def build_delete(self) -> Tuple[str, Tuple[Any, ...]]:
        """
        Build DELETE query.

        Returns:
            Tuple of (SQL query string, parameters tuple)
        """
        pass

    @abstractmethod
    def build_count(self) -> Tuple[str, Tuple[Any, ...]]:
        """
        Build COUNT query.

        Returns:
            Tuple of (SQL query string, parameters tuple)
        """
        pass

    def reset(self) -> "BaseQueryBuilder":
        """Reset all query parameters."""
        self._table = None
        self._columns = []
        self._where_conditions = []
        self._where_params = []
        self._order_by = []
        self._limit_value = None
        self._offset_value = None
        self._distinct = False
        self._distinct_on = None
        return self


class PostgreSQLQueryBuilder(BaseQueryBuilder):
    """PostgreSQL-specific query builder implementation."""

    def build_select(self) -> Tuple[str, Tuple[Any, ...]]:
        """Build SELECT query for PostgreSQL."""
        table_name = self._get_table_name()
        columns = ", ".join(self._columns) if self._columns else "*"

        # Handle DISTINCT
        distinct_clause = ""
        if self._distinct:
            if self._distinct_on:
                distinct_cols = ", ".join(self._distinct_on)
                distinct_clause = f"DISTINCT ON ({distinct_cols}) "
            else:
                distinct_clause = "DISTINCT "

        # Build query
        query = f"SELECT {distinct_clause}{columns} FROM {table_name}"

        # Add WHERE clause
        if self._where_conditions:
            where_clause = "".join(self._where_conditions)
            query += f" WHERE {where_clause}"

        # Add ORDER BY
        if self._order_by:
            order_clause = ", ".join(self._order_by)
            query += f" ORDER BY {order_clause}"

        # Add LIMIT
        if self._limit_value is not None:
            query += f" LIMIT {self._limit_value}"

        # Add OFFSET
        if self._offset_value is not None:
            query += f" OFFSET {self._offset_value}"

        return query, tuple(self._where_params)

    def build_insert(self, data: Dict[str, Any]) -> Tuple[str, Tuple[Any, ...]]:
        """Build INSERT query for PostgreSQL."""
        if not data:
            raise ValueError("Insert data cannot be empty")

        table_name = self._get_table_name()
        columns = ", ".join(data.keys())
        placeholders = ", ".join(["%s"] * len(data))
        values = tuple(data.values())

        query = f"INSERT INTO {table_name} ({columns}) VALUES ({placeholders})"

        return query, values

    def build_update(self, data: Dict[str, Any]) -> Tuple[str, Tuple[Any, ...]]:
        """Build UPDATE query for PostgreSQL."""
        if not data:
            raise ValueError("Update data cannot be empty")

        if not self._where_conditions:
            raise ValueError("UPDATE query requires WHERE conditions")

        table_name = self._get_table_name()
        set_clause = ", ".join([f"{col} = %s" for col in data.keys()])
        update_params = list(data.values())

        query = f"UPDATE {table_name} SET {set_clause}"

        # Add WHERE clause
        where_clause = "".join(self._where_conditions)
        query += f" WHERE {where_clause}"

        # Combine update params with where params
        all_params = update_params + self._where_params

        return query, tuple(all_params)

    def build_delete(self) -> Tuple[str, Tuple[Any, ...]]:
        """Build DELETE query for PostgreSQL."""
        if not self._where_conditions:
            raise ValueError("DELETE query requires WHERE conditions for safety")

        table_name = self._get_table_name()
        query = f"DELETE FROM {table_name}"

        # Add WHERE clause
        where_clause = "".join(self._where_conditions)
        query += f" WHERE {where_clause}"

        return query, tuple(self._where_params)

    def build_count(self) -> Tuple[str, Tuple[Any, ...]]:
        """Build COUNT query for PostgreSQL."""
        table_name = self._get_table_name()
        query = f"SELECT COUNT(*) AS count FROM {table_name}"

        # Add WHERE clause
        if self._where_conditions:
            where_clause = "".join(self._where_conditions)
            query += f" WHERE {where_clause}"

        return query, tuple(self._where_params)


def create_query_builder(schema: str = None) -> PostgreSQLQueryBuilder:
    """
    Factory function to create a PostgreSQL query builder.

    Args:
        schema: Database schema name

    Returns:
        PostgreSQLQueryBuilder instance
    """
    return PostgreSQLQueryBuilder(schema=schema)
