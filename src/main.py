"""FastAPI production web app with UI, health check, rate limiting, and pilot telemetry."""

from __future__ import annotations

import time
import uuid
from pathlib import Path
from typing import List

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from src.service import RateLimitExceeded, SlidingWindowRateLimiter, answer_copilot_query
from src.telemetry import TelemetryStore


class AskRequest(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=64)
    query: str = Field(..., min_length=3, max_length=500)


class AskResponse(BaseModel):
    request_id: str
    answer: str
    citations: List[str]
    latency_ms: float
    cost_usd: float


class FeedbackRequest(BaseModel):
    request_id: str
    user_id: str
    helpful: bool
    comment: str = ""


def create_app(
    db_path: Path = Path("data/copilot_telemetry.db"),
    rate_limit_per_min: int = 20,
) -> FastAPI:
    app = FastAPI(title="Enterprise AI Ops Copilot", version="1.0.0")
    store = TelemetryStore(db_path=db_path)
    limiter = SlidingWindowRateLimiter(max_requests=rate_limit_per_min, window_seconds=60)

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "service": "ai-copilot-fastapi-docker"}

    @app.get("/", response_class=HTMLResponse)
    def ui() -> str:
        return """<!doctype html>
<html>
<head><meta charset="utf-8"><title>Enterprise AI Ops Copilot</title>
<style>body{font-family:system-ui,sans-serif;max-width:720px;margin:2rem auto;padding:0 1rem;color:#111}
input,button{padding:.6rem;font-size:1rem}button{cursor:pointer}.card{background:#f5f7fa;padding:1rem;border-radius:8px;margin-top:1rem}</style>
</head>
<body>
<h1>Enterprise AI Ops Copilot</h1>
<p>Ask about Warehouse SLAs, P1 incident escalations, or refund thresholds.</p>
<input id="uid" value="pilot-user-1" placeholder="Pilot User ID"/>
<input id="q" style="width:60%" placeholder="Ask a question..."/>
<button onclick="ask()">Ask</button>
<div id="out" class="card" style="display:none"></div>
<script>
async function ask(){
  const r = await fetch('/api/ask',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({user_id:uid.value,query:q.value})});
  const d = await r.json();
  out.style.display='block';
  out.innerText = d.answer ? d.answer + ' (' + d.latency_ms + ' ms)' : JSON.stringify(d);
}
</script>
</body></html>"""

    @app.post("/api/ask", response_model=AskResponse)
    def ask(req: AskRequest) -> AskResponse:
        try:
            limiter.check_and_record(req.user_id)
        except RateLimitExceeded as exc:
            raise HTTPException(status_code=429, detail=str(exc))

        t0 = time.perf_counter()
        result = answer_copilot_query(req.query)
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        request_id = str(uuid.uuid4())
        store.log_request(
            request_id=request_id,
            user_id=req.user_id,
            query=req.query,
            latency_ms=latency_ms,
            cost_usd=float(result["cost_usd"]),
        )
        return AskResponse(
            request_id=request_id,
            answer=str(result["answer"]),
            citations=list(result["citations"]),
            latency_ms=latency_ms,
            cost_usd=float(result["cost_usd"]),
        )

    @app.post("/api/feedback")
    def feedback(req: FeedbackRequest) -> dict:
        store.log_feedback(req.request_id, req.user_id, req.helpful, req.comment)
        return {"recorded": True, "request_id": req.request_id}

    @app.get("/api/metrics")
    def metrics() -> dict:
        return store.get_pilot_metrics()

    return app


app = create_app()
