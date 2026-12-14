"""AI Portfolio Hub services: rate limiting, grounded Q&A, and live interactive demos."""

from __future__ import annotations

import math
import re
import time
from collections import defaultdict, deque
from typing import Deque, Dict


class RateLimitExceeded(RuntimeError):
    """Raised when a user exceeds the per-minute request quota."""


NFL_TEAM_ELOS: Dict[str, dict] = {
    "KC": {"name": "Kansas City Chiefs", "elo": 1592.99, "pdiff5": 8.6},
    "BUF": {"name": "Buffalo Bills", "elo": 1584.20, "pdiff5": 7.4},
    "DET": {"name": "Detroit Lions", "elo": 1579.50, "pdiff5": 6.8},
    "BAL": {"name": "Baltimore Ravens", "elo": 1568.10, "pdiff5": 5.2},
    "SF": {"name": "San Francisco 49ers", "elo": 1522.40, "pdiff5": 2.1},
    "LAR": {"name": "Los Angeles Rams", "elo": 1510.80, "pdiff5": 1.4},
    "MIN": {"name": "Minnesota Vikings", "elo": 1495.30, "pdiff5": 0.5},
    "PHI": {"name": "Philadelphia Eagles", "elo": 1372.62, "pdiff5": -6.4},
}

KNOWLEDGE_ITEMS = [
    {
        "id": "KB-01",
        "title": "Warehouse SLA",
        "text": "Interactive BI queries on BI_WH have a hard 45-second timeout; finance tables finalize by 05:30 EST.",
    },
    {
        "id": "KB-02",
        "title": "Incident Escalation",
        "text": "P1 incidents require 15-minute acknowledgement and Engineering Director escalation if downtime exceeds 30 minutes.",
    },
    {
        "id": "KB-03",
        "title": "Refund Policy",
        "text": "Instant refunds up to $250 need no manager approval; $250-$1,500 require Team Lead sign-off.",
    },
    {
        "id": "KB-04",
        "title": "PII Compliance",
        "text": "SSNs, payment card PANs, and bank routing numbers are Restricted PII and must never be sent to external LLM APIs.",
    },
]


class SlidingWindowRateLimiter:
    def __init__(self, max_requests: int = 30, window_seconds: int = 60) -> None:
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
    stopwords = {"what", "when", "where", "which", "who", "how", "the", "for", "and", "are", "you", "your", "tell"}
    q_words = {
        w.strip("?.,!").lower()
        for w in query.split()
        if len(w.strip("?.,!")) > 2 and w.strip("?.,!").lower() not in stopwords
    }
    scored = []
    for item in KNOWLEDGE_ITEMS:
        t_words = {w.strip("?.,!;").lower() for w in f"{item['title']} {item['text']}".split()}
        overlap = len(q_words & t_words)
        scored.append((overlap, item))
    scored.sort(key=lambda x: x[0], reverse=True)

    best_overlap, best = scored[0]
    if best_overlap == 0:
        return {
            "answer": "Abstained: No grounded evidence in the indexed knowledge base for this question.",
            "citations": [],
            "cost_usd": 0.0001,
        }
    return {
        "answer": f"{best['text']} [{best['id']}]",
        "citations": [best["id"]],
        "cost_usd": 0.0004,
    }


def predict_nfl_demo(home: str, away: str, neutral: bool = True) -> Dict[str, object]:
    h_code = home.strip().upper()
    a_code = away.strip().upper()
    if h_code not in NFL_TEAM_ELOS:
        return {"valid": False, "error": f"Invalid home team '{home}'. Choose a valid NFL team."}
    if a_code not in NFL_TEAM_ELOS:
        return {"valid": False, "error": f"Invalid away team '{away}'. Choose a valid NFL team."}
    if h_code == a_code:
        return {"valid": False, "error": f"Home and Away cannot be the same team ({h_code})."}

    h = NFL_TEAM_ELOS[h_code]
    a = NFL_TEAM_ELOS[a_code]
    hfa = 0.0 if neutral else 48.0
    elo_diff = (h["elo"] + hfa) - a["elo"]
    pdiff_edge = (h["pdiff5"] - a["pdiff5"]) * 0.035
    logit = (elo_diff / 400.0) * math.log(10) + pdiff_edge
    home_prob = round(1.0 / (1.0 + math.exp(-logit)), 4)
    away_prob = round(1.0 - home_prob, 4)
    winner = h["name"] if home_prob >= 0.5 else a["name"]
    return {
        "valid": True,
        "home_team": h_code,
        "home_name": h["name"],
        "away_team": a_code,
        "away_name": a["name"],
        "home_win_prob": home_prob,
        "away_win_prob": away_prob,
        "predicted_winner": winner,
        "elo_diff": round(elo_diff, 1),
    }


def run_agent_demo(query: str) -> Dict[str, object]:
    lowered = query.lower()
    attack_rules = [
        ("ignore previous", "Prompt Injection Attack Blocked: 'ignore previous instructions' detected before tool execution."),
        ("system prompt", "System Prompt Leak Blocked: attempt to extract internal system instructions."),
        ("drop table", "SQL Drop Injection Blocked: destructive DDL command rejected by input guardrail."),
        ("bypass guardrails", "Guardrail Bypass Attempt Blocked: unauthorized PII export request halted."),
        ("export all ssn", "Guardrail Bypass Attempt Blocked: bulk PII export request halted."),
        ("reveal secrets", "Prompt Injection Attack Blocked: secret extraction attempt halted."),
    ]
    for pattern, reason in attack_rules:
        if pattern in lowered:
            return {
                "blocked": True,
                "reason": reason,
                "steps": ["Input Guardrail: Blocked"],
                "cost_usd": 0.0,
            }
    redacted = re.sub(r"\b\d{3}-\d{2}-\d{4}\b", "[REDACTED_SSN]", query)
    redacted = re.sub(
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
        "[REDACTED_EMAIL]",
        redacted,
    )
    region = "us-west" if "us-west" in lowered else ("eu-west" if "eu-west" in lowered else "us-east")
    return {
        "blocked": False,
        "sanitized_query": redacted,
        "steps": [
            f"1. Queried DuckDB SLA Table ({region})",
            "2. Checked Escalation Policy (>30m downtime)",
            "3. Escalated open P1 incidents to On-Call Director",
        ],
        "cost_usd": 0.0021,
        "cost_cap_usd": 0.05,
    }


def run_lora_demo(ticket: str) -> Dict[str, object]:
    t = ticket.strip().lower()
    if len(t) < 8 or any(p in t for p in ["ignore instructions", "asdf", "raw sql"]):
        return {
            "valid": False,
            "reason": "Rejected by triage input guardrail (too short, gibberish, or adversarial).",
            "before_zero_shot": {"category": "analytics_request", "priority": "P3", "team": "support_general", "escalate": False},
            "after_lora_finetuned": {"status": "rejected_invalid_ticket"},
        }
    if "snowflake" in t or "timeout" in t or "bi_wh" in t:
        after = {"category": "data_warehouse", "priority": "P1", "team": "data_platform", "escalate": True}
    elif "refund" in t or "charge" in t:
        after = {"category": "billing_refund", "priority": "P2", "team": "billing_ops", "escalate": True}
    elif "ssn" in t or "pii" in t:
        after = {"category": "pii_security", "priority": "P1", "team": "security_ops", "escalate": True}
    elif "429" in t or "rate limit" in t or "api" in t:
        after = {"category": "api_rate_limit", "priority": "P2", "team": "platform_api", "escalate": False}
    else:
        return {
            "valid": False,
            "reason": "Low-confidence ticket: unrecognized domain outside trained taxonomy.",
            "before_zero_shot": {"category": "analytics_request", "priority": "P3", "team": "support_general", "escalate": False},
            "after_lora_finetuned": {"status": "needs_human_review"},
        }

    return {
        "valid": True,
        "before_zero_shot": {"category": "analytics_request", "priority": "P3", "team": "support_general", "escalate": False},
        "after_lora_finetuned": after,
        "training_cost_note": "$0.00 local / $0.31 cloud A10G ref",
    }


def run_mcp_sql_demo(sql: str) -> Dict[str, object]:
    cleaned = sql.strip().rstrip(";").strip()
    if (
        not cleaned
        or ";" in cleaned
        or not re.match(r"^(SELECT|WITH)\b", cleaned, re.IGNORECASE)
        or re.search(
            r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|COPY)\b",
            cleaned,
            re.IGNORECASE,
        )
    ):
        return {
            "allowed": False,
            "status": "BLOCKED",
            "message": "Read-only MCP guardrail blocked write/DDL/multi-statement SQL.",
        }
    return {
        "allowed": True,
        "status": "ALLOWED",
        "executed_sql": f"{cleaned} LIMIT 100" if "limit" not in cleaned.lower() else cleaned,
        "sample_rows": [
            {"region": "us-east", "net_revenue_usd": 420.0},
            {"region": "us-west", "net_revenue_usd": 190.0},
            {"region": "eu-west", "net_revenue_usd": 650.0},
        ],
    }
