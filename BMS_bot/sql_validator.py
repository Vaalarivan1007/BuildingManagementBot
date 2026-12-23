from __future__ import annotations

import re

import sqlparse
from sqlglot import exp, parse
from sqlglot.errors import ErrorLevel, SqlglotError
from sqlglot.optimizer.scope import traverse_scope


class ValidationError(Exception):
    pass


# Permit the functions needed for telemetry calculations and date bucketing.
TELEMETRY_FUNCTIONS = frozenset("""
ABS AVG CAST CEIL COALESCE CONCAT COUNT CURDATE CURRENT_DATE CURRENT_TIMESTAMP DATE
DATE_ADD DATE_DIFF DATE_FORMAT DATE_SUB DATEDIFF DAY DAY_OF_MONTH EXTRACT FLOOR FROM_UNIXTIME
GREATEST HOUR IF IFNULL LAG LEAD LEAST LOWER MAX MIN MINUTE MONTH NOW NULLIF
RANK DENSE_RANK ROUND ROW_NUMBER STDDEV STDDEV_POP STDDEV_SAMP STR_TO_DATE SUM
TIME TIME_FORMAT TIMESTAMP_DIFF TIMESTAMPDIFF TIME_TO_STR TS_OR_DS_TO_DATE
UNIX_TIMESTAMP UNIX_TO_STR UNIX_TO_TIME
UPPER VARIANCE VAR_POP VAR_SAMP WEEK YEAR
""".split())


def validate_sql(sql: str, known_tables: list[str]) -> str:
    if not sql or not sql.strip() or len(sql) > 12000:
        raise ValidationError("Expected a single bounded SQL query.")
    cleaned = re.sub(r"^\x60{3}(?:sql)?\s*|\s*\x60{3}$", "", sql.strip(), flags=re.IGNORECASE)
    try:
        statements = parse(cleaned, read="mysql")
        if len(statements) != 1 or not isinstance(statements[0], (exp.Select, exp.SetOperation)):
            raise ValidationError("Only one read-only query is allowed.")
        query = statements[0]

        for node in query.walk():
            if node.comments or isinstance(node, (
                exp.Into, exp.Lock, exp.Parameter, exp.SessionParameter, exp.PropertyEQ,
                exp.Command, exp.DDL, exp.DML, exp.Hint, exp.Dot,
            )):
                raise ValidationError("Unsupported SQL clause or directive.")
            if isinstance(node, exp.Func) and not isinstance(node, exp.Case):
                name = node.name if isinstance(node, exp.Anonymous) else node.sql_name()
                if name.upper() not in TELEMETRY_FUNCTIONS:
                    raise ValidationError(
                        "Unsupported telemetry function. For Unix timestamps, use "
                        "FROM_UNIXTIME, UNIX_TIMESTAMP, or DATE_FORMAT."
                    )
            if isinstance(node, exp.Table) and (
                node.db or node.catalog or not isinstance(node.this, exp.Identifier)
            ):
                raise ValidationError("Only local telemetry tables are allowed.")

        known = set(known_tables)
        if not known:
            raise ValidationError("No telemetry tables are available.")
        scopes = traverse_scope(query)
        if not scopes:
            raise ValidationError("Unable to resolve query sources.")
        for scope in scopes:
            for _, source in scope.selected_sources.values():
                if isinstance(source, exp.Table) and source.name not in known:
                    raise ValidationError("Query references a table outside the active schema.")

        limit = query.args.get("limit")
        if limit is not None:
            value = limit.expression
            if not isinstance(value, exp.Literal) or not value.is_int:
                raise ValidationError("Expected a numeric result limit.")
            if 0 <= int(value.this) <= 500:
                return query.sql(dialect="mysql", unsupported_level=ErrorLevel.RAISE)
        return query.limit(500).sql(dialect="mysql", unsupported_level=ErrorLevel.RAISE)
    except (SqlglotError, RecursionError) as exc:
        raise ValidationError("Unable to validate the MySQL query.") from exc


def format_sql(sql: str) -> str:
    return sqlparse.format(sql, reindent=True, keyword_case="upper")
