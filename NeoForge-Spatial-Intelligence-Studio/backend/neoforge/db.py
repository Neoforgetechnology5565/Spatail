"""Tiny SQLite persistence layer (projects, datasets, jobs, validations, exports, settings)."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from typing import Any, Iterable

from .config import paths

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, module TEXT NOT NULL, description TEXT DEFAULT '',
  config TEXT DEFAULT '{}', created_at REAL, updated_at REAL);
CREATE TABLE IF NOT EXISTS datasets(
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, name TEXT, kind TEXT, filename TEXT, path TEXT,
  size INTEGER, meta TEXT DEFAULT '{}', created_at REAL);
CREATE TABLE IF NOT EXISTS jobs(
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, module TEXT NOT NULL, status TEXT, params TEXT,
  result TEXT, summary TEXT, error TEXT, dataset_ids TEXT, review TEXT DEFAULT '{}',
  created_at REAL, duration_s REAL);
CREATE TABLE IF NOT EXISTS validations(
  id TEXT PRIMARY KEY, job_id TEXT, project_id TEXT, module TEXT, report TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS exports(
  id TEXT PRIMARY KEY, project_id TEXT, job_id TEXT, name TEXT, format TEXT, path TEXT, size INTEGER, created_at REAL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS test_runs(id TEXT PRIMARY KEY, suite TEXT, results TEXT, created_at REAL);
"""

JSON_COLS = {"config", "meta", "params", "result", "summary", "dataset_ids", "review", "report", "results"}


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


class Database:
    def __init__(self, path) -> None:
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def execute(self, sql: str, args: Iterable[Any] = ()) -> None:
        with self._lock:
            self._conn.execute(sql, tuple(args))
            self._conn.commit()

    def query(self, sql: str, args: Iterable[Any] = ()) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(sql, tuple(args)).fetchall()
        return [self._decode(dict(r)) for r in rows]

    def one(self, sql: str, args: Iterable[Any] = ()) -> dict | None:
        rows = self.query(sql, args)
        return rows[0] if rows else None

    @staticmethod
    def _decode(row: dict) -> dict:
        for k in JSON_COLS & row.keys():
            v = row[k]
            if isinstance(v, str):
                try:
                    row[k] = json.loads(v)
                except Exception:
                    pass
        return row

    @staticmethod
    def dumps(obj: Any) -> str:
        return json.dumps(obj, default=_json_default)

    def insert(self, table: str, data: dict) -> None:
        cols = ",".join(data)
        marks = ",".join("?" for _ in data)
        vals = [self.dumps(v) if k in JSON_COLS else v for k, v in data.items()]
        self.execute(f"INSERT OR REPLACE INTO {table}({cols}) VALUES({marks})", vals)

    def update(self, table: str, key: str, data: dict) -> None:
        sets = ",".join(f"{k}=?" for k in data)
        vals = [self.dumps(v) if k in JSON_COLS else v for k, v in data.items()]
        self.execute(f"UPDATE {table} SET {sets} WHERE id=?", [*vals, key])


def _json_default(o):
    import numpy as np

    if isinstance(o, np.generic):
        return o.item()
    if isinstance(o, np.ndarray):
        return o.tolist()
    raise TypeError(type(o))


def now() -> float:
    return time.time()


db = Database(paths.db)
