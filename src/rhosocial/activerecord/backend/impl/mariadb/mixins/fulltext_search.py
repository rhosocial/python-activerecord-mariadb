# src/rhosocial/activerecord/backend/impl/mariadb/mixins/fulltext_search.py
"""MariaDB full-text search mixin.

MariaDB full-text search features:
- FULLTEXT indexes (InnoDB 10.0+, MyISAM all versions)
- FULLTEXT parser plugins (10.0+)
- Query expansion mode
- MATCH ... AGAINST expression
"""
from typing import List, Optional, Tuple, TYPE_CHECKING

if TYPE_CHECKING:
    from ..expression.functions.match_against import MariaDBMatchAgainstExpression


class MariaDBFullTextSearchMixin:
    """MariaDB full-text search mixin.

    MariaDB full-text search features:
    - FULLTEXT indexes (InnoDB 10.0+, MyISAM all versions)
    - FULLTEXT parser plugins (10.0+)
    - Query expansion mode
    - MATCH ... AGAINST expression
    """
    # Each member answers its own question; there is no group-level gate.
    __capability_gate__ = False

    def supports_fulltext_index(self) -> bool:
        """MariaDB supports FULLTEXT indexes (MyISAM all versions, InnoDB 10.0+)."""
        return True

    def supports_fulltext_parser(self) -> bool:
        """MariaDB supports FULLTEXT parser plugins (5.x+)."""
        return True

    def supports_fulltext_query_expansion(self) -> bool:
        """MariaDB supports QUERY EXPANSION."""
        return True

    def _format_fulltext_index_options_parts(
        self,
        index_name: str,
        columns: List[str],
        index_type: Optional[str] = None,
        parser_name: Optional[str] = None
    ) -> Tuple[str, tuple]:
        """Format FULLTEXT index options for CREATE TABLE / ALTER TABLE.

        Args:
            index_name: Index name
            columns: Indexed columns
            index_type: Index type (ignored for FULLTEXT)
            parser_name: Parser name for full-text search

        Returns:
            Tuple of (SQL string, parameters tuple)
        """
        col_parts = [self.format_identifier(c) for c in columns]
        sql = f"FULLTEXT {self.format_identifier(index_name)} ({', '.join(col_parts)})"
        if parser_name:
            sql += f" WITH PARSER {self.format_identifier(parser_name)}"
        return sql, ()

    def format_match_against_expression(self, expr: "MariaDBMatchAgainstExpression") -> Tuple[str, tuple]:
        """Format a :class:`MariaDBMatchAgainstExpression` node."""
        cols_sql = ", ".join(self.format_identifier(c) for c in expr.columns)

        placeholder = self.get_parameter_placeholder()
        search_sql = placeholder
        search_params = (expr.search_string,)

        mode = expr.mode
        if mode:
            mode_upper = mode.upper()
            if mode_upper == "NATURAL_LANGUAGE":
                mode_str = "IN NATURAL LANGUAGE MODE"
            elif mode_upper == "BOOLEAN":
                mode_str = "IN BOOLEAN MODE"
            elif mode_upper == "QUERY_EXPANSION":
                mode_str = "IN NATURAL LANGUAGE MODE WITH QUERY EXPANSION"
            else:
                mode_str = ""
        else:
            mode_str = "IN NATURAL LANGUAGE MODE"

        sql = f"MATCH({cols_sql}) AGAINST({search_sql} {mode_str})"
        if expr.alias:
            sql = f"{sql} AS {self.format_identifier(expr.alias)}"
        return sql, search_params


__all__ = ['MariaDBFullTextSearchMixin']