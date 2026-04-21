from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any


class MemoryStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _init_db(self) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    command_text TEXT NOT NULL,
                    plan_json TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    status TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS assets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    asset_type TEXT NOT NULL,
                    path TEXT NOT NULL,
                    meta_json TEXT NOT NULL,
                    tag TEXT DEFAULT '',
                    project TEXT DEFAULT ''
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS preferences (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            # Ensure tag/project columns exist for existing databases.
            self._ensure_columns(conn)

    def _ensure_columns(self, conn: sqlite3.Connection) -> None:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(assets)").fetchall()}
        if "tag" not in cols:
            conn.execute("ALTER TABLE assets ADD COLUMN tag TEXT DEFAULT ''")
        if "project" not in cols:
            conn.execute("ALTER TABLE assets ADD COLUMN project TEXT DEFAULT ''")

    # ----- history -------------------------------------------------------

    def add_history(self, command_text: str, plan: list[dict[str, Any]], result: list[dict[str, Any]], status: str) -> None:
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO history (created_at, command_text, plan_json, result_json, status) VALUES (?, ?, ?, ?, ?)",
                (
                    datetime.utcnow().isoformat(),
                    command_text,
                    json.dumps(plan, ensure_ascii=False),
                    json.dumps(result, ensure_ascii=False),
                    status,
                ),
            )

    # ----- assets --------------------------------------------------------

    def add_asset(
        self,
        asset_type: str,
        path: str,
        meta: dict[str, Any] | None = None,
        tag: str = "",
        project: str = "",
    ) -> None:
        meta = meta or {}
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO assets (created_at, asset_type, path, meta_json, tag, project) VALUES (?, ?, ?, ?, ?, ?)",
                (datetime.utcnow().isoformat(), asset_type, path, json.dumps(meta, ensure_ascii=False), tag, project),
            )

    def latest_assets(self, asset_type: str, limit: int = 10) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT created_at, asset_type, path, meta_json, tag, project FROM assets WHERE asset_type = ? ORDER BY id DESC LIMIT ?",
                (asset_type, limit),
            ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def latest_file(self, asset_type: str) -> dict[str, Any] | None:
        """Return the single most-recent asset of the given type."""
        results = self.latest_assets(asset_type, limit=1)
        return results[0] if results else None

    def latest_by_tag(self, tag: str, limit: int = 10) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT created_at, asset_type, path, meta_json, tag, project FROM assets WHERE tag = ? ORDER BY id DESC LIMIT ?",
                (tag, limit),
            ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def latest_by_project(self, project: str, limit: int = 10) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT created_at, asset_type, path, meta_json, tag, project FROM assets WHERE project = ? ORDER BY id DESC LIMIT ?",
                (project, limit),
            ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    # ----- preferences ---------------------------------------------------

    def set_pref(self, key: str, value: str) -> None:
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO preferences (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def get_pref(self, key: str, default: str = "") -> str:
        with self._conn() as conn:
            row = conn.execute("SELECT value FROM preferences WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default

    # ----- internal ------------------------------------------------------

    @staticmethod
    def _row_to_dict(row: tuple) -> dict[str, Any]:
        created_at, a_type, path, meta_json, tag, project = row
        return {
            "created_at": created_at,
            "asset_type": a_type,
            "path": path,
            "meta": json.loads(meta_json),
            "tag": tag,
            "project": project,
        }
