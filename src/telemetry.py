"""SQLite-backed pilot user telemetry, latency, cost, and CSAT feedback store."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Dict, List


class TelemetryStore:
    def __init__(self, db_path: Path = Path("data/copilot_telemetry.db")) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._init_schema()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS requests_log (
                request_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                query TEXT NOT NULL,
                latency_ms REAL NOT NULL,
                cost_usd REAL NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS feedback_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                helpful INTEGER NOT NULL,
                comment TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        self.conn.commit()

    def log_request(
        self, request_id: str, user_id: str, query: str, latency_ms: float, cost_usd: float
    ) -> None:
        self.conn.execute(
            "INSERT INTO requests_log (request_id, user_id, query, latency_ms, cost_usd) VALUES (?, ?, ?, ?, ?)",
            (request_id, user_id, query, latency_ms, cost_usd),
        )
        self.conn.commit()

    def log_feedback(
        self, request_id: str, user_id: str, helpful: bool, comment: str = ""
    ) -> None:
        self.conn.execute(
            "INSERT INTO feedback_log (request_id, user_id, helpful, comment) VALUES (?, ?, ?, ?)",
            (request_id, user_id, int(helpful), comment),
        )
        self.conn.commit()

    def get_pilot_metrics(self) -> Dict[str, object]:
        req_row = self.conn.execute(
            "SELECT COUNT(*), COUNT(DISTINCT user_id), COALESCE(AVG(latency_ms), 0), COALESCE(SUM(cost_usd), 0) FROM requests_log"
        ).fetchone()
        fb_row = self.conn.execute(
            "SELECT COUNT(*), COALESCE(AVG(helpful), 0) FROM feedback_log"
        ).fetchone()
        return {
            "total_requests": int(req_row[0]),
            "active_pilot_users": int(req_row[1]),
            "avg_latency_ms": round(float(req_row[2]), 2),
            "total_cost_usd": round(float(req_row[3]), 6),
            "feedback_submissions": int(fb_row[0]),
            "helpful_rate": round(float(fb_row[1]), 4),
        }

    def get_recent_logs(self, limit: int = 15) -> List[Dict[str, object]]:
        rows = self.conn.execute(
            """
            SELECT r.user_id, r.query, r.latency_ms, f.helpful, COALESCE(f.comment, ''), r.created_at
            FROM requests_log r
            LEFT JOIN feedback_log f ON r.request_id = f.request_id
            ORDER BY r.created_at DESC, r.rowid DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [
            {
                "user_id": row[0],
                "query": row[1],
                "latency_ms": round(float(row[2]), 2),
                "helpful": None if row[3] is None else bool(row[3]),
                "comment": row[4],
                "created_at": row[5],
            }
            for row in rows
        ]
