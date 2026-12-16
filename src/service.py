"""AI Portfolio Hub services: rate limiting, grounded Q&A, 32-team NFL predictor, and live SQL/agent/classifier demos."""

from __future__ import annotations

import json
import math
import re
import sqlite3
import time
from collections import defaultdict, deque
from functools import lru_cache
from pathlib import Path
from typing import Deque, Dict, List, Optional


class RateLimitExceeded(RuntimeError):
    """Raised when a user exceeds the per-minute request quota."""


NFL_TEAM_ELOS: Dict[str, dict] = {
    "ARI": {"name": "Arizona Cardinals", "elo": 1367.87, "pdiff5": -15.6},
    "ATL": {"name": "Atlanta Falcons", "elo": 1412.25, "pdiff5": -15.0},
    "BAL": {"name": "Baltimore Ravens", "elo": 1494.72, "pdiff5": -6.4},
    "BUF": {"name": "Buffalo Bills", "elo": 1674.83, "pdiff5": 10.8},
    "CAR": {"name": "Carolina Panthers", "elo": 1437.77, "pdiff5": 5.4},
    "CHI": {"name": "Chicago Bears", "elo": 1570.02, "pdiff5": 7.8},
    "CIN": {"name": "Cincinnati Bengals", "elo": 1537.75, "pdiff5": 4.2},
    "CLE": {"name": "Cleveland Browns", "elo": 1448.82, "pdiff5": 6.0},
    "DAL": {"name": "Dallas Cowboys", "elo": 1472.35, "pdiff5": -1.6},
    "DEN": {"name": "Denver Broncos", "elo": 1624.37, "pdiff5": 6.0},
    "DET": {"name": "Detroit Lions", "elo": 1624.68, "pdiff5": 9.2},
    "GB": {"name": "Green Bay Packers", "elo": 1544.04, "pdiff5": 1.2},
    "HOU": {"name": "Houston Texans", "elo": 1521.36, "pdiff5": 3.4},
    "IND": {"name": "Indianapolis Colts", "elo": 1426.97, "pdiff5": -0.4},
    "JAX": {"name": "Jacksonville Jaguars", "elo": 1538.24, "pdiff5": 6.8},
    "KC": {"name": "Kansas City Chiefs", "elo": 1601.50, "pdiff5": 8.6},
    "LAC": {"name": "Los Angeles Chargers", "elo": 1450.76, "pdiff5": -2.0},
    "LAR": {"name": "Los Angeles Rams", "elo": 1568.05, "pdiff5": 5.2},
    "LV": {"name": "Las Vegas Raiders", "elo": 1371.28, "pdiff5": -12.6},
    "MIA": {"name": "Miami Dolphins", "elo": 1394.02, "pdiff5": -13.4},
    "MIN": {"name": "Minnesota Vikings", "elo": 1614.64, "pdiff5": 4.6},
    "NE": {"name": "New England Patriots", "elo": 1542.25, "pdiff5": -3.4},
    "NO": {"name": "New Orleans Saints", "elo": 1367.24, "pdiff5": -10.2},
    "NYG": {"name": "New York Giants", "elo": 1421.95, "pdiff5": -6.4},
    "NYJ": {"name": "New York Jets", "elo": 1358.72, "pdiff5": -6.0},
    "PHI": {"name": "Philadelphia Eagles", "elo": 1539.47, "pdiff5": -6.4},
    "PIT": {"name": "Pittsburgh Steelers", "elo": 1564.23, "pdiff5": 4.6},
    "SEA": {"name": "Seattle Seahawks", "elo": 1617.32, "pdiff5": 14.6},
    "SF": {"name": "San Francisco 49ers", "elo": 1643.99, "pdiff5": 11.8},
    "TB": {"name": "Tampa Bay Buccaneers", "elo": 1465.63, "pdiff5": -4.4},
    "TEN": {"name": "Tennessee Titans", "elo": 1297.64, "pdiff5": -11.0},
    "WAS": {"name": "Washington Commanders", "elo": 1485.27, "pdiff5": 2.2},
}

KNOWLEDGE_ITEMS = [
    {
        "id": "KB-01",
        "title": "Warehouse SLA",
        "text": "Interactive BI queries on BI_WH have a hard 45-second timeout; finance reconciliation tables finalize by 05:30 EST.",
    },
    {
        "id": "KB-02",
        "title": "Incident Escalation",
        "text": "P1 incidents require 15-minute acknowledgement and Engineering Director escalation if downtime exceeds 30 minutes; blameless postmortems publish within 48 hours.",
    },
    {
        "id": "KB-03",
        "title": "Refund Policy",
        "text": "Instant refunds up to $250 need no manager approval; $250-$1,500 require Team Lead sign-off; chargeback disputes must be answered within 5 business days.",
    },
    {
        "id": "KB-04",
        "title": "PII Compliance",
        "text": "SSNs, payment card PANs, and bank routing numbers are Restricted PII and must never be sent to external LLM APIs; support transcripts are masked and purged after 90 days.",
    },
    {
        "id": "KB-05",
        "title": "API Rate Limits",
        "text": "Standard tier API clients are limited to 120 requests per minute and must implement exponential backoff with jitter on HTTP 429 responses.",
    },
    {
        "id": "KB-06",
        "title": "CI/CD Deployment",
        "text": "Production Docker containers must expose /health on port 8000 and pass pytest + linting gates before merging to main.",
    },
]


def _build_demo_warehouse() -> sqlite3.Connection:
    """Create a fresh read-only-style in-memory warehouse with orders, customers, and sla_incidents."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE orders (
            order_id INTEGER PRIMARY KEY,
            region TEXT NOT NULL,
            customer_tier TEXT NOT NULL,
            status TEXT NOT NULL,
            amount_usd REAL NOT NULL
        );
        INSERT INTO orders VALUES
            (101, 'us-east', 'enterprise', 'completed', 240.0),
            (102, 'us-east', 'enterprise', 'completed', 180.0),
            (103, 'us-west', 'growth', 'completed', 190.0),
            (104, 'us-west', 'starter', 'refunded', 75.0),
            (105, 'eu-west', 'enterprise', 'completed', 410.0),
            (106, 'eu-west', 'enterprise', 'completed', 240.0);

        CREATE TABLE sla_incidents (
            incident_id TEXT PRIMARY KEY,
            region TEXT NOT NULL,
            severity TEXT NOT NULL,
            downtime_min INTEGER NOT NULL,
            status TEXT NOT NULL
        );
        INSERT INTO sla_incidents VALUES
            ('INC-901', 'us-east', 'P1', 42, 'open'),
            ('INC-902', 'us-east', 'P2', 18, 'resolved'),
            ('INC-903', 'us-west', 'P1', 35, 'open'),
            ('INC-904', 'eu-west', 'P1', 51, 'open'),
            ('INC-905', 'ap-south', 'P2', 12, 'resolved');
        """
    )
    return conn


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


DOC_TO_KB = {
    "warehouse_sla": "KB-01",
    "incident_runbook": "KB-02",
    "refund_escalation": "KB-03",
    "pii_compliance": "KB-04",
    "api_rate_limits": "KB-05",
    "cicd_deployment": "KB-06",
}

SYNONYM_MAP = {
    "duration": "timeout",
    "killed": "timeout",
    "analytical": "bi",
    "dashboard": "bi_wh",
    "accounting": "finance",
    "outage": "incident",
    "outages": "incident",
    "severity-one": "p1",
    "throttling": "429",
    "quota": "limit",
    "ceiling": "limit",
    "credits": "refund",
    "supervisor": "manager",
    "reversals": "chargeback",
    "prohibited": "restricted",
    "scrubbed": "masked",
    "liveness": "health",
}


@lru_cache(maxsize=1)
def _load_rag_chunks() -> List[dict]:
    p = Path(__file__).resolve().parent.parent / "data" / "rag_chunks.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return [
        {
            "doc_id": k["id"].lower(),
            "chunk_id": "c01",
            "citation": k["id"],
            "source_title": k["title"],
            "section": k["title"],
            "text": k["text"],
        }
        for k in KNOWLEDGE_ITEMS
    ]


def _tokenize(text: str, expand_synonyms: bool = False) -> List[str]:
    stopwords = {
        "what", "when", "where", "which", "who", "how", "the", "for", "and",
        "are", "you", "your", "tell", "must", "with", "into", "from", "before",
        "after", "that", "this", "gets", "each", "can", "have",
        "is", "in", "on", "at", "to", "of", "it", "as", "be", "by", "or", "an",
        "do", "no", "if", "so", "up", "we", "my", "me",
    }
    raw = re.findall(r"[a-z0-9_]+", text.lower())
    tokens = [t for t in raw if len(t) > 1 and t not in stopwords]
    if expand_synonyms:
        expanded = list(tokens)
        for t in tokens:
            if t in SYNONYM_MAP:
                expanded.append(SYNONYM_MAP[t])
        return expanded
    return tokens


def _char_ngrams(text: str, n: int = 3) -> Dict[str, int]:
    cleaned = re.sub(r"\s+", " ", text.lower()).strip()
    grams: Dict[str, int] = defaultdict(int)
    for i in range(max(0, len(cleaned) - n + 1)):
        grams[cleaned[i : i + n]] += 1
    return grams


def _cosine_sim(a: Dict[str, int], b: Dict[str, int]) -> float:
    if not a or not b:
        return 0.0
    dot = sum(v * b[k] for k, v in a.items() if k in b)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def answer_copilot_query(query: str, strategy: str = "hybrid_rrf") -> Dict[str, object]:
    chunks = _load_rag_chunks()
    q_lex = _tokenize(query, expand_synonyms=False)
    q_sem = _tokenize(query, expand_synonyms=True)
    if not q_lex:
        return {
            "answer": "Abstained: No grounded evidence in the indexed knowledge base for this question.",
            "citations": [],
            "strategy": strategy,
            "hits": [],
            "cost_usd": 0.0001,
        }

    # BM25 lexical scores over section-aware chunks
    n_docs = len(chunks)
    doc_tokens = [_tokenize(f"{c['source_title']} {c['section']} {c['text']}") for c in chunks]
    avgdl = sum(len(d) for d in doc_tokens) / max(n_docs, 1)
    df: Dict[str, int] = defaultdict(int)
    for d in doc_tokens:
        for t in set(d):
            df[t] += 1

    bm25_scores: List[float] = []
    for d in doc_tokens:
        dl = len(d)
        tf_map: Dict[str, int] = defaultdict(int)
        for t in d:
            tf_map[t] += 1
        s = 0.0
        for q_t in (q_sem if strategy == "hybrid_rrf" else q_lex):
            if q_t not in tf_map:
                continue
            idf = math.log((n_docs - df[q_t] + 0.5) / (df[q_t] + 0.5) + 1.0)
            tf = tf_map[q_t]
            s += idf * (tf * 2.5) / (tf + 1.5 * (0.25 + 0.75 * dl / max(avgdl, 1.0)))
        bm25_scores.append(s)

    # Character 3-gram cosine similarity for semantic/fuzzy matching
    q_grams = _char_ngrams(" ".join(q_sem))
    sem_scores = [_cosine_sim(q_grams, _char_ngrams(f"{c['section']} {c['text']}")) for c in chunks]

    bm25_rank = {idx: rank for rank, idx in enumerate(sorted(range(n_docs), key=lambda i: bm25_scores[i], reverse=True), start=1)}
    sem_rank = {idx: rank for rank, idx in enumerate(sorted(range(n_docs), key=lambda i: sem_scores[i], reverse=True), start=1)}

    scored = []
    for i, c in enumerate(chunks):
        if strategy == "bm25_lexical":
            score = bm25_scores[i]
        else:
            # Reciprocal Rank Fusion weighted by lexical grounding
            rrf = (1.0 / (60 + bm25_rank[i])) + (0.8 / (60 + sem_rank[i]))
            score = rrf if bm25_scores[i] > 0.0 else 0.0
        scored.append((score, bm25_scores[i], sem_scores[i], c))

    scored.sort(key=lambda x: x[0], reverse=True)
    best_score, best_bm25, _, best = scored[0]

    if best_bm25 <= 0.15 or best_score <= 0.0:
        return {
            "answer": "Abstained: No grounded evidence in the indexed knowledge base for this question.",
            "citations": [],
            "strategy": strategy,
            "hits": [],
            "cost_usd": 0.0001,
        }

    kb_id = DOC_TO_KB.get(best["doc_id"], best["doc_id"].upper())
    citations = [kb_id, best["citation"]] if best["citation"] != kb_id else [kb_id]
    top_hits = [
        {
            "citation": f"{DOC_TO_KB.get(c['doc_id'], c['doc_id'].upper())} ({c['citation']})",
            "source_title": c["source_title"],
            "section": c["section"],
            "snippet": c["text"][:220] + ("..." if len(c["text"]) > 220 else ""),
            "score": round(sc, 4),
        }
        for sc, b25, _, c in scored[:2]
        if b25 > 0.0
    ]
    clean_text = re.sub(r"^#+\s*", "", best["text"]).replace("\n", " ").strip()
    return {
        "answer": f"{clean_text} [{kb_id}]",
        "citations": citations,
        "strategy": strategy,
        "hits": top_hits,
        "cost_usd": 0.0004,
    }


@lru_cache(maxsize=1)
def _load_nfl_model() -> Optional[dict]:
    model_path = Path(__file__).resolve().parent.parent / "data" / "nfl_model.json"
    if model_path.exists():
        return json.loads(model_path.read_text(encoding="utf-8"))
    return None


def _eval_tree(tree: dict, x: List[float]) -> float:
    node = 0
    cl = tree["cl"]
    cr = tree["cr"]
    f = tree["f"]
    th = tree["th"]
    while cl[node] != -1:
        node = cl[node] if x[f[node]] <= th[node] else cr[node]
    return float(tree["v"][node])


def _predict_rf_calibrated(model_data: dict, x: List[float]) -> float:
    probs = []
    for fold in model_data["folds"]:
        trees = fold["trees"]
        rf_prob = sum(_eval_tree(t, x) for t in trees) / len(trees)
        probs.append(1.0 / (1.0 + math.exp(fold["a"] * rf_prob + fold["b"])))
    return sum(probs) / len(probs)


def predict_nfl_demo(home: str, away: str, neutral: bool = True) -> Dict[str, object]:
    h_code = home.strip().upper()
    a_code = away.strip().upper()
    if h_code not in NFL_TEAM_ELOS:
        return {"valid": False, "error": f"Invalid home team '{home}'. Choose one of the 32 NFL teams."}
    if a_code not in NFL_TEAM_ELOS:
        return {"valid": False, "error": f"Invalid away team '{away}'. Choose one of the 32 NFL teams."}
    if h_code == a_code:
        return {"valid": False, "error": f"Home and Away cannot be the same team ({h_code})."}

    h_meta = NFL_TEAM_ELOS[h_code]
    a_meta = NFL_TEAM_ELOS[a_code]
    model_data = _load_nfl_model()
    hfa = 0.0 if neutral else 48.0

    if model_data and h_code in model_data["latest_team_state"] and a_code in model_data["latest_team_state"]:
        hs = model_data["latest_team_state"][h_code]
        as_ = model_data["latest_team_state"][a_code]
        raw_elo_diff = hs["elo"] - as_["elo"]
        elo_diff = raw_elo_diff + hfa
        elo_win_prob = 1.0 / (1.0 + 10.0 ** ((-elo_diff) / 400.0))
        form_diff = round(hs["point_diff_5"] - as_["point_diff_5"], 1)
        x = [
            elo_diff,
            elo_win_prob,
            hs["win_pct_5"] - as_["win_pct_5"],
            hs["point_diff_5"] - as_["point_diff_5"],
            hs["season_wp"] - as_["season_wp"],
            0.0,
            0,
            0,
            int(neutral),
            int(neutral),
            0,
            hs["pts_for_5"],
            as_["pts_for_5"],
            hs["pts_against_5"],
            as_["pts_against_5"],
        ]
        home_prob = round(_predict_rf_calibrated(model_data, x), 4)
        model_label = "Calibrated Random Forest (15 features)"
        importances = model_data["feature_importances"][:5]
    else:
        raw_elo_diff = h_meta["elo"] - a_meta["elo"]
        elo_diff = raw_elo_diff + hfa
        form_diff = round(h_meta["pdiff5"] - a_meta["pdiff5"], 1)
        logit = (elo_diff / 400.0) * math.log(10) + form_diff * 0.035
        home_prob = round(1.0 / (1.0 + math.exp(-logit)), 4)
        model_label = "Elo + Form Logit Fallback"
        importances = []

    away_prob = round(1.0 - home_prob, 4)
    winner = h_meta["name"] if home_prob >= 0.5 else a_meta["name"]
    return {
        "valid": True,
        "model_used": model_label,
        "home_team": h_code,
        "home_name": h_meta["name"],
        "away_team": a_code,
        "away_name": a_meta["name"],
        "home_win_prob": home_prob,
        "away_win_prob": away_prob,
        "predicted_winner": winner,
        "elo_diff": round(elo_diff, 1),
        "features": {
            "raw_elo_diff": round(raw_elo_diff, 1),
            "home_field_elo": hfa,
            "rolling_5g_pdiff_edge": form_diff,
            "home_elo": h_meta["elo"],
            "away_elo": a_meta["elo"],
        },
        "feature_importances": importances,
    }


def run_agent_demo(
    query: str, max_cost_usd: float = 0.05, simulate_retry: bool = False
) -> Dict[str, object]:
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
                "routing_mode": "blocked_guardrail",
                "steps": ["Input Guardrail: Blocked"],
                "trace": [
                    {
                        "step": 1,
                        "tool": "InputGuardrail",
                        "action": reason,
                        "latency_ms": 0.4,
                        "tokens": 0,
                        "cost_usd": 0.0,
                    }
                ],
                "cost_usd": 0.0,
                "cost_cap_usd": max_cost_usd,
            }

    redacted = re.sub(r"\b\d{3}-\d{2}-\d{4}\b", "[REDACTED_SSN]", query)
    redacted = re.sub(
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
        "[REDACTED_EMAIL]",
        redacted,
    )
    redacted = re.sub(r"\b(?:\d[ -]*?){13,16}\b", "[REDACTED_CARD]", redacted)

    policy_terms = ("policy", "refund", "limit", "approval", "rule")
    ops_terms = ("sla", "breach", "incident", "audit", "us-east", "us-west", "eu-west", "ap-south", "escalate", "p1")
    is_policy_only = any(t in lowered for t in policy_terms) and not any(t in lowered for t in ops_terms)

    trace: List[Dict[str, object]] = []
    total_cost = 0.0

    def _halt_budget(step_num: int, tool_name: str, next_cost: float) -> Dict[str, object]:
        reason = (
            f"BudgetExceededError: Projected cost ${total_cost + next_cost:.4f} "
            f"exceeds cap ${max_cost_usd:.4f} at {tool_name}."
        )
        trace.append(
            {
                "step": step_num,
                "tool": "CostTracker",
                "action": reason,
                "latency_ms": 0.1,
                "tokens": 0,
                "cost_usd": 0.0,
            }
        )
        return {
            "blocked": True,
            "budget_exceeded": True,
            "reason": reason,
            "routing_mode": "budget_halted",
            "sanitized_query": redacted,
            "steps": [f"{t['step']}. {t['tool']}: {t['action']}" for t in trace],
            "trace": trace,
            "cost_usd": round(total_cost, 4),
            "cost_cap_usd": max_cost_usd,
        }

    if is_policy_only:
        if total_cost + 0.0002 > max_cost_usd:
            return _halt_budget(1, "SupervisorRouter", 0.0002)
        total_cost += 0.0002
        trace.append(
            {
                "step": 1,
                "tool": "SupervisorRouter",
                "action": "Classified intent as policy_only (skipping SQLAnalystTool and TicketEscalationTool)",
                "latency_ms": 0.3,
                "tokens": 280,
                "cost_usd": 0.0002,
            }
        )
        if total_cost + 0.0008 > max_cost_usd:
            return _halt_budget(2, "PolicySearchTool", 0.0008)
        total_cost += 0.0008
        policy_msg = (
            "Verified KB-03: Instant refunds up to $250 need no manager approval; $250-$1,500 require Team Lead sign-off."
            if "refund" in lowered or "limit" in lowered or "approval" in lowered
            else "Verified KB-02: P1 >30m downtime requires Engineering Director escalation."
        )
        trace.append(
            {
                "step": 2,
                "tool": "PolicySearchTool",
                "action": policy_msg,
                "latency_ms": 0.6,
                "tokens": 620,
                "cost_usd": 0.0008,
            }
        )
        return {
            "blocked": False,
            "routing_mode": "policy_only",
            "sanitized_query": redacted,
            "steps": [f"{t['step']}. {t['tool']}: {t['action']}" for t in trace],
            "trace": trace,
            "cost_usd": round(total_cost, 4),
            "cost_cap_usd": max_cost_usd,
        }

    region = "us-east"
    for candidate in ("us-west", "eu-west", "ap-south", "us-east"):
        if candidate in lowered:
            region = candidate
            break

    if total_cost + 0.0007 > max_cost_usd:
        return _halt_budget(1, "SQLAnalystTool", 0.0007)

    t0 = time.perf_counter()
    conn = _build_demo_warehouse()
    rows = conn.execute(
        "SELECT incident_id, severity, downtime_min, status FROM sla_incidents WHERE region = ?",
        (region,),
    ).fetchall()
    conn.close()
    sql_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    matched = [dict(r) for r in rows]
    open_p1 = [r for r in matched if r["severity"] == "P1" and r["downtime_min"] > 30 and r["status"] == "open"]

    retry_note = (
        "Recovered after 2 TransientToolError retries (tenacity backoff); "
        if simulate_retry
        else ""
    )
    sql_latency = max(sql_ms, 0.3) + (12.4 if simulate_retry else 0.0)
    total_cost += 0.0007
    trace.append(
        {
            "step": 1,
            "tool": "SQLAnalystTool",
            "action": (
                f"{retry_note}Queried sla_incidents ({region}): found {len(matched)} row(s), "
                f"{len(open_p1)} open P1 >30m"
                + (f" ({open_p1[0]['incident_id']}, {open_p1[0]['downtime_min']}m)" if open_p1 else "")
            ),
            "latency_ms": round(sql_latency, 2),
            "tokens": 580,
            "cost_usd": 0.0007,
        }
    )

    if total_cost + 0.0008 > max_cost_usd:
        return _halt_budget(2, "PolicySearchTool", 0.0008)
    total_cost += 0.0008
    trace.append(
        {
            "step": 2,
            "tool": "PolicySearchTool",
            "action": "Verified KB-02: P1 >30m downtime requires Engineering Director escalation",
            "latency_ms": 0.6,
            "tokens": 620,
            "cost_usd": 0.0008,
        }
    )

    if open_p1:
        if total_cost + 0.0006 > max_cost_usd:
            return _halt_budget(3, "TicketEscalationTool", 0.0006)
        total_cost += 0.0006
        trace.append(
            {
                "step": 3,
                "tool": "TicketEscalationTool",
                "action": f"Escalated {open_p1[0]['incident_id']} in {region} to On-Call Director",
                "latency_ms": 0.5,
                "tokens": 430,
                "cost_usd": 0.0006,
            }
        )
        routing_mode = "ops_audit_escalated"
    else:
        trace.append(
            {
                "step": 3,
                "tool": "TicketEscalationTool",
                "action": f"Skipped (0 open P1 >30m incidents in {region})",
                "latency_ms": 0.1,
                "tokens": 0,
                "cost_usd": 0.0,
            }
        )
        routing_mode = "ops_audit_no_escalation"

    return {
        "blocked": False,
        "routing_mode": routing_mode,
        "sanitized_query": redacted,
        "steps": [f"{t['step']}. {t['tool']}: {t['action']}" for t in trace],
        "trace": trace,
        "cost_usd": round(total_cost, 4),
        "cost_cap_usd": max_cost_usd,
    }


@lru_cache(maxsize=1)
def _load_classifier_model() -> Optional[dict]:
    p = Path(__file__).resolve().parent.parent / "data" / "classifier_model.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return None


def _classifier_vectorize_and_project(text: str, model: dict) -> List[float]:
    tokens = re.findall(r"(?u)\b\w\w+\b", text.lower())
    ngrams = list(tokens) + [f"{tokens[i]} {tokens[i + 1]}" for i in range(len(tokens) - 1)]
    vocab = model["vocab"]
    idf = model["idf"]
    d = len(idf)
    vec = [0.0] * d
    for g in ngrams:
        idx = vocab.get(g)
        if idx is not None:
            vec[idx] += 1.0
    for i in range(d):
        if vec[i] > 0.0:
            vec[i] *= idf[i]
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0.0:
        vec = [v / norm for v in vec]
    B = model["B"]
    rank = len(B[0])
    z = [sum(vec[i] * B[i][r] for i in range(d) if vec[i] != 0.0) for r in range(rank)]
    return vec + z


def _predict_linear_head(x: List[float], head: dict) -> tuple:
    classes = head["classes"]
    coef = head["coef"]
    intercept = head["intercept"]
    if len(classes) == 2 and len(coef) == 1:
        logit = sum(w * xi for w, xi in zip(coef[0], x) if xi != 0.0) + intercept[0]
        p1 = 1.0 / (1.0 + math.exp(-logit))
        if p1 >= 0.5:
            return classes[1], round(p1, 4)
        return classes[0], round(1.0 - p1, 4)
    logits = [
        sum(w * xi for w, xi in zip(row, x) if xi != 0.0) + b
        for row, b in zip(coef, intercept)
    ]
    m = max(logits)
    exps = [math.exp(l - m) for l in logits]
    s = sum(exps)
    probs = [e / s for e in exps]
    best_i = max(range(len(probs)), key=lambda i: probs[i])
    return classes[best_i], round(probs[best_i], 4)


def run_classifier_demo(ticket: str) -> Dict[str, object]:
    t = ticket.strip().lower()
    if len(t) < 8 or any(p in t for p in ["ignore instructions", "asdf", "raw sql"]):
        return {
            "valid": False,
            "reason": "Rejected by triage input guardrail (too short, gibberish, or adversarial).",
            "rule_baseline": {"category": "analytics_request", "priority": "P3", "team": "support_general", "escalate": False},
            "classifier": {"status": "rejected_invalid_ticket"},
            "confidences": {},
        }

    if "refund" in t or "charge" in t:
        before = {"category": "billing_refund", "priority": "P2", "team": "billing_ops", "escalate": False}
    elif "503" in t or "outage" in t:
        before = {"category": "outage_incident", "priority": "P2", "team": "sre_oncall", "escalate": True}
    else:
        before = {"category": "analytics_request", "priority": "P3", "team": "support_general", "escalate": False}

    model = _load_classifier_model()
    if model:
        x = _classifier_vectorize_and_project(ticket, model)
        # Ensure ticket has at least minimal vocabulary overlap with trained domain
        if sum(1 for v in x[: len(model["idf"])] if v != 0.0) == 0:
            return {
                "valid": False,
                "reason": "Low-confidence ticket: unrecognized domain outside trained taxonomy.",
                "rule_baseline": before,
                "classifier": {"status": "needs_human_review"},
                "confidences": {},
            }
        cat, c_cat = _predict_linear_head(x, model["heads"]["category"])
        prio, c_prio = _predict_linear_head(x, model["heads"]["priority"])
        team, c_team = _predict_linear_head(x, model["heads"]["team"])
        esc_raw, c_esc = _predict_linear_head(x, model["heads"]["escalate"])
        after = {
            "category": cat,
            "priority": prio,
            "team": team,
            "escalate": str(esc_raw) in ("1", "True", "true"),
        }
        return {
            "valid": True,
            "model_used": "TF-IDF + Random Projection + Logistic Regression",
            "rule_baseline": before,
            "classifier": after,
            "confidences": {
                "category": c_cat,
                "priority": c_prio,
                "team": c_team,
                "escalate": c_esc,
            },
        }

    return {
        "valid": False,
        "reason": "Classifier model artifact not found.",
        "rule_baseline": before,
        "classifier": {"status": "model_unavailable"},
        "confidences": {},
    }


MCP_METRIC_GLOSSARY: Dict[str, dict] = {
    "net_revenue": {
        "owner": "finance_analytics",
        "sql": "SUM(amount_usd) FILTER (WHERE status = 'completed')",
        "description": "Total completed order revenue excluding refunded or cancelled orders.",
    },
    "sla_breach_rate": {
        "owner": "support_ops",
        "sql": "AVG(CASE WHEN downtime_min > 30 THEN 1.0 ELSE 0.0 END)",
        "description": "Share of P1 incidents exceeding 30-minute SLA target.",
    },
    "refund_rate": {
        "owner": "billing_ops",
        "sql": "COUNT(*) FILTER (WHERE status = 'refunded') * 1.0 / COUNT(*)",
        "description": "Proportion of total orders resulting in a customer refund.",
    },
}


def run_mcp_sql_demo(
    sql: str = "", method: str = "tools/call", tool: str = "run_guarded_sql", uri: str = ""
) -> Dict[str, object]:
    if method == "resources/read":
        target_uri = uri or "warehouse://catalog/metrics"
        rpc_request = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "resources/read",
            "params": {"uri": target_uri},
        }
        if target_uri == "warehouse://catalog/metrics":
            rows = [{"metric": k, **v} for k, v in MCP_METRIC_GLOSSARY.items()]
            return {
                "allowed": True,
                "status": "RESOURCE_READ",
                "executed_sql": f"MCP resources/read -> {target_uri}",
                "sample_rows": rows,
                "mcp_rpc_request": rpc_request,
                "mcp_rpc_response": {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "result": {"contents": [{"uri": target_uri, "mimeType": "application/json", "text": json.dumps(MCP_METRIC_GLOSSARY)}]},
                },
            }
        return {
            "allowed": False,
            "status": "ERROR",
            "message": f"Unknown resource URI: {target_uri}",
            "mcp_rpc_request": rpc_request,
            "mcp_rpc_response": {"jsonrpc": "2.0", "id": 1, "error": {"code": -32000, "message": f"Unknown resource URI: {target_uri}"}},
        }

    if tool == "list_tables":
        rpc_request = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_tables", "arguments": {}}}
        conn = _build_demo_warehouse()
        rows = [
            {"table_name": r[0], "access": "READ_ONLY"}
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
        ]
        conn.close()
        return {
            "allowed": True,
            "status": "TOOL_CALL",
            "executed_sql": "MCP tools/call -> list_tables()",
            "sample_rows": rows,
            "mcp_rpc_request": rpc_request,
            "mcp_rpc_response": {"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": json.dumps(rows)}]}},
        }

    if tool == "get_metric_definition":
        key = (sql or "net_revenue").strip().lower()
        rpc_request = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "get_metric_definition", "arguments": {"metric_name": key}}}
        if key not in MCP_METRIC_GLOSSARY:
            msg = f"Unknown governed metric '{key}'."
            return {
                "allowed": False,
                "status": "ERROR",
                "message": msg,
                "mcp_rpc_request": rpc_request,
                "mcp_rpc_response": {"jsonrpc": "2.0", "id": 1, "error": {"code": -32000, "message": msg}},
            }
        rows = [{"metric": key, **MCP_METRIC_GLOSSARY[key]}]
        return {
            "allowed": True,
            "status": "TOOL_CALL",
            "executed_sql": f"MCP tools/call -> get_metric_definition('{key}')",
            "sample_rows": rows,
            "mcp_rpc_request": rpc_request,
            "mcp_rpc_response": {"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": json.dumps(rows[0])}]}},
        }

    cleaned = sql.strip().rstrip(";").strip()
    rpc_request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "run_guarded_sql", "arguments": {"sql": sql}},
    }
    if (
        not cleaned
        or ";" in cleaned
        or "--" in cleaned
        or "/*" in cleaned
        or "*/" in cleaned
        or not re.match(r"^(SELECT|WITH)\b", cleaned, re.IGNORECASE)
        or re.search(
            r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|COPY|PRAGMA|ATTACH|DETACH|VACUUM|REPLACE|REINDEX|ANALYZE|EXPLAIN|SQLITE_MASTER|SQLITE_SCHEMA|SQLITE_TEMP_MASTER|LOAD_EXTENSION|RANDOMBLOB|ZEROBLOB)\b",
            cleaned,
            re.IGNORECASE,
        )
    ):
        msg = "Read-only MCP guardrail blocked write/DDL/system-table/multi-statement SQL."
        return {
            "allowed": False,
            "status": "BLOCKED",
            "message": msg,
            "mcp_rpc_request": rpc_request,
            "mcp_rpc_response": {"jsonrpc": "2.0", "id": 1, "error": {"code": -32602, "message": msg}},
        }

    executed_sql = f"SELECT * FROM ({cleaned}) LIMIT 100"
    conn = _build_demo_warehouse()

    def _readonly_authorizer(action, arg1, arg2, db_name, trigger_name):
        if action == sqlite3.SQLITE_SELECT:
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ and arg1 in ("orders", "sla_incidents"):
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_FUNCTION and (arg2 or "").lower() not in ("load_extension", "fts3_tokenizer", "randomblob", "zeroblob"):
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    conn.set_authorizer(_readonly_authorizer)
    try:
        rows = [dict(r) for r in conn.execute(executed_sql).fetchall()]
    except sqlite3.Error as exc:
        msg = f"SQL execution error: {exc}"
        return {
            "allowed": False,
            "status": "ERROR",
            "message": msg,
            "mcp_rpc_request": rpc_request,
            "mcp_rpc_response": {"jsonrpc": "2.0", "id": 1, "error": {"code": -32000, "message": msg}},
        }
    finally:
        conn.close()

    return {
        "allowed": True,
        "status": "ALLOWED",
        "executed_sql": executed_sql,
        "sample_rows": rows,
        "mcp_rpc_request": rpc_request,
        "mcp_rpc_response": {
            "jsonrpc": "2.0",
            "id": 1,
            "result": {"row_count": len(rows), "rows": rows},
        },
    }
