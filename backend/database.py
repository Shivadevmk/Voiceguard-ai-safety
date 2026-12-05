from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Generator, Sequence
from urllib.parse import unquote


class DBConnection:
    def __init__(self, connection, postgres: bool = False):
        self._connection = connection
        self._postgres = postgres

    def execute(self, query: str, parameters: Sequence = ()):
        if self._postgres:
            query = query.replace("?", "%s")
        return self._connection.execute(query, parameters)

    def commit(self) -> None:
        self._connection.commit()

    def rollback(self) -> None:
        self._connection.rollback()

    def close(self) -> None:
        self._connection.close()


class Database:
    def __init__(self, database_url: str):
        self.database_url = database_url
        self.postgres = database_url.startswith(("postgresql://", "postgresql+psycopg://"))
        if not self.postgres and not database_url.startswith("sqlite:///"):
            raise ValueError("DATABASE_URL must use SQLite or PostgreSQL")
        self.path = None if self.postgres else unquote(database_url[len("sqlite:///"):])
        if self.path and self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)

    def _open(self) -> DBConnection:
        if self.postgres:
            import psycopg
            from psycopg.rows import dict_row

            url = self.database_url.replace("postgresql+psycopg://", "postgresql://", 1)
            return DBConnection(psycopg.connect(url, row_factory=dict_row), postgres=True)
        connection = sqlite3.connect(
            self.path or ":memory:",
            timeout=30.0,
            check_same_thread=False,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return DBConnection(connection)

    @contextmanager
    def connection(self) -> Generator[DBConnection, None, None]:
        connection = self._open()
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        with self.connection() as connection:
            if self.path and self.path != ":memory:":
                connection.execute("PRAGMA journal_mode = WAL")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS policies (
                    key TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    description TEXT NOT NULL,
                    trigger_terms TEXT NOT NULL,
                    enabled BOOLEAN NOT NULL DEFAULT TRUE
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS calls (
                    call_id TEXT PRIMARY KEY,
                    agent_name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    risk_score REAL NOT NULL DEFAULT 0,
                    duration_seconds INTEGER NOT NULL DEFAULT 0,
                    transcript TEXT NOT NULL,
                    findings TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    evaluated_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS alerts (
                    id TEXT PRIMARY KEY,
                    call_id TEXT NOT NULL REFERENCES calls(call_id) ON DELETE CASCADE,
                    policy_key TEXT NOT NULL,
                    policy_name TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    explanation TEXT NOT NULL,
                    evidence TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'open',
                    created_at TEXT NOT NULL,
                    UNIQUE(call_id, policy_key)
                )
                """
            )
            connection.execute("CREATE INDEX IF NOT EXISTS idx_calls_evaluated ON calls(evaluated_at)")
            connection.execute("CREATE INDEX IF NOT EXISTS idx_alerts_created ON alerts(created_at)")
            connection.execute("CREATE INDEX IF NOT EXISTS idx_alerts_status ON alerts(status)")
