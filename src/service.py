"""AI Copilot core service with sliding-window rate limiting and cited answers."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Deque, Dict, List


class RateLimitExceeded(RuntimeError):
    """Raised when a user exceeds the per-minute request quota."""


KNOWLEDGE_ITEMS = [
    {
        "id": "KB-01",
        "title": "Warehouse SLA",
        "text": "Interactive BI queries on BI_WH have a hard 45-second timeout; finance tables finalize by 05:30 EST.",
    },
    {
        "id": "KB-02",
        "title": "Incident Escalation",
        "text": "P1 incidents require 15-minute acknowledgement and Director escalation if downtime exceeds 30 minutes.",
    },
    {
        "id": "KB-03",
        "title": "Refund Policy",
        "text": "Instant refunds up to $250 need no manager approval; $250-$1,500 require Team Lead sign-off.",
    },
]


class SlidingWindowRateLimiter:
    def __init__(self, max_requests: int = 20, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def check_and_record(self, user_id: str) -> None:
        now = time.time()
        q = self._hits[user_id]
        while q and (now - q[0]) > self.window_seconds:
            q.popleft()
        if len(q) >= self.max_requests:
            raise RateLimitExceeded(
                f"Rate limit exceeded for user '{user_id}' ({self.max_requests}/{self.window_seconds}s)."
            )
        q.append(now)


def answer_copilot_query(query: str) -> Dict[str, object]:
    q_words = {w.strip("?.,!").lower() for w in query.split() if len(w) > 2}
    scored = []
    for item in KNOWLEDGE_ITEMS:
        t_words = {w.strip("?.,!;").lower() for w in f"{item['title']} {item['text']}".split()}
        overlap = len(q_words & t_words)
        scored.append((overlap, item))
    scored.sort(key=lambda x: x[0], reverse=True)

    best_overlap, best = scored[0]
    if best_overlap == 0:
        return {
            "answer": "No matching enterprise policy found. Try asking about Warehouse SLAs, P1 incidents, or refunds.",
            "citations": [],
            "cost_usd": 0.0001,
        }
    return {
        "answer": f"{best['text']} [{best['id']}]",
        "citations": [best["id"]],
        "cost_usd": 0.0004,
    }
