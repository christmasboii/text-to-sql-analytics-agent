"""Read-only SQL execution with a SELECT-only guard, row limit and timeout.

Defence in depth:
1. guard(): rejects anything that is not a single SELECT/WITH statement or that mentions
   file/extension/settings functions, before it reaches the database;
2. the DuckDB connection is opened read_only with external access disabled, so even a query that
   slipped past the guard cannot write, attach, read local files or reach the network;
3. results are capped at ROW_LIMIT rows and queries are interrupted after QUERY_TIMEOUT_S.
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field

import duckdb

from src.config import DB_PATH, QUERY_TIMEOUT_S, ROW_LIMIT

FORBIDDEN = [
    "insert", "update", "delete", "drop", "create", "alter", "attach", "detach", "copy", "export",
    "import", "pragma", "install", "load", "call", "set", "reset", "checkpoint", "vacuum", "truncate",
    "grant", "revoke", "replace", "merge", "use", "begin", "commit", "rollback", "execute", "prepare",
]
FORBIDDEN_FUNCS = [
    "read_csv", "read_csv_auto", "read_parquet", "read_json", "read_json_auto", "read_text", "read_blob",
    "glob", "parquet_scan", "csv_scan", "sniff_csv", "query_table", "query", "getenv", "current_setting",
    "duckdb_settings", "duckdb_secrets", "duckdb_extensions", "httpfs", "sqlite_scan", "postgres_scan",
]


class GuardError(ValueError):
    pass


def _strip(sql: str) -> str:
    sql = re.sub(r"--[^\n]*", " ", sql)
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    sql = re.sub(r"'(?:[^']|'')*'", "''", sql)  # blank out string literals
    return sql


def guard(sql: str) -> str:
    if not sql or not sql.strip():
        raise GuardError("empty query")
    body = _strip(sql).strip().rstrip(";").strip()
    if ";" in body:
        raise GuardError("only a single statement is allowed")
    low = body.lower()
    if not re.match(r"^(select|with)\b", low):
        raise GuardError("only SELECT queries are allowed")
    words = set(re.findall(r"[a-z_]+", low))
    bad = sorted(words & set(FORBIDDEN))
    if bad:
        raise GuardError(f"forbidden keyword(s): {', '.join(bad)}")
    for f in FORBIDDEN_FUNCS:
        if re.search(rf"\b{f}\s*\(", low):
            raise GuardError(f"forbidden function: {f}")
    return sql.strip().rstrip(";")


def connect() -> duckdb.DuckDBPyConnection:
    return duckdb.connect(str(DB_PATH), read_only=True, config={"enable_external_access": False})


@dataclass
class QueryResult:
    sql: str
    columns: list[str] = field(default_factory=list)
    rows: list[tuple] = field(default_factory=list)
    truncated: bool = False
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None

    def preview(self, n: int = 15) -> str:
        if self.error:
            return f"ERROR: {self.error}"
        head = " | ".join(self.columns)
        body = "\n".join(" | ".join(str(v) for v in r) for r in self.rows[:n])
        more = f"\n... ({len(self.rows)} rows{', truncated' if self.truncated else ''})" if len(self.rows) > n else ""
        return f"{head}\n{body}{more}" if self.rows else f"{head}\n(0 rows)"


def run_sql(sql: str, limit: int = ROW_LIMIT, timeout_s: int = QUERY_TIMEOUT_S) -> QueryResult:
    try:
        clean = guard(sql)
    except GuardError as e:
        return QueryResult(sql=sql, error=f"blocked by guard: {e}")
    con = connect()
    timer = threading.Timer(timeout_s, con.interrupt)
    timer.start()
    try:
        cur = con.execute(clean)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchmany(limit + 1)
        return QueryResult(sql=clean, columns=cols, rows=rows[:limit], truncated=len(rows) > limit)
    except duckdb.InterruptException:
        return QueryResult(sql=clean, error=f"query timed out after {timeout_s}s")
    except duckdb.Error as e:
        return QueryResult(sql=clean, error=str(e).split("\n")[0][:500])
    finally:
        timer.cancel()
        con.close()
