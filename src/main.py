"""FastAPI production web app serving the 6-Project AI Engineering Portfolio Hub."""

from __future__ import annotations

import time
import uuid
from pathlib import Path
from typing import List

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from src.pages import (
    render_agent_page,
    render_lora_page,
    render_mcp_page,
    render_nfl_page,
    render_rag_page,
    render_telemetry_page,
)
from src.service import (
    RateLimitExceeded,
    SlidingWindowRateLimiter,
    answer_copilot_query,
    predict_nfl_demo,
    run_agent_demo,
    run_lora_demo,
    run_mcp_sql_demo,
)
from src.telemetry import TelemetryStore


class AskRequest(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=64)
    query: str = Field(..., min_length=3, max_length=500)
    strategy: str = Field(default="hybrid_rrf")


class AskResponse(BaseModel):
    request_id: str
    answer: str
    citations: List[str]
    strategy: str = "hybrid_rrf"
    hits: List[dict] = Field(default_factory=list)
    latency_ms: float
    cost_usd: float


class FeedbackRequest(BaseModel):
    request_id: str
    user_id: str
    helpful: bool
    comment: str = ""


class NFLRequest(BaseModel):
    home: str = "KC"
    away: str = "PHI"
    neutral: bool = True


class TextRequest(BaseModel):
    text: str = Field(..., min_length=2, max_length=500)


class AgentRequest(BaseModel):
    text: str = Field(..., min_length=2, max_length=500)
    max_cost_usd: float = Field(default=0.05, gt=0.0, le=1.0)
    simulate_retry: bool = False


class MCPRequest(BaseModel):
    text: str = Field(default="", max_length=500)
    method: str = "tools/call"
    tool: str = "run_guarded_sql"
    uri: str = ""


PORTFOLIO_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI Engineering Portfolio: 6 Live Projects</title>
<style>
  :root{
    --bg:#050814;--card:rgba(15,23,42,0.82);--border:rgba(148,163,184,0.18);
    --text:#f1f5f9;--muted:#94a3b8;--cyan:#22d3ee;--indigo:#6366f1;--green:#10b981;--red:#f43f5e;
  }
  *{box-sizing:border-box}
  body{
    margin:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Inter,sans-serif;
    color:var(--text);min-height:100vh;display:flex;flex-direction:column;
    background-color:var(--bg);
    background-image:
      radial-gradient(circle at 12% 10%, rgba(34,211,238,0.12), transparent 34%),
      radial-gradient(circle at 88% 12%, rgba(99,102,241,0.15), transparent 36%),
      linear-gradient(rgba(148,163,184,0.04) 1px, transparent 1px),
      linear-gradient(90deg, rgba(148,163,184,0.04) 1px, transparent 1px);
    background-size:100% 100%, 100% 100%, 38px 38px, 38px 38px;
  }
  .nav-wrap{background:rgba(5,8,20,0.85);backdrop-filter:blur(12px);border-bottom:1px solid var(--border);position:sticky;top:0;z-index:20}
  .nav{max-width:1240px;margin:0 auto;padding:12px 24px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px}
  .brand{font-weight:700;font-size:1.05rem;display:flex;align-items:center;gap:9px;text-decoration:none;color:var(--text)}
  .dot{width:10px;height:10px;border-radius:50%;background:var(--green);box-shadow:0 0 10px var(--green), 0 0 0 3px rgba(16,185,129,0.22);display:inline-block}
  .nav-links{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
  .pill{padding:6px 12px;border-radius:999px;font-size:.8rem;font-weight:600;text-decoration:none;border:1px solid var(--border);color:#cbd5e1;background:rgba(15,23,42,0.7);transition:all .15s ease}
  .pill:hover{border-color:rgba(34,211,238,0.5);color:#fff}
  .pill.live{background:rgba(16,185,129,0.15);color:#6ee7b7;border-color:rgba(16,185,129,0.35)}
  .hero{text-align:center;padding:38px 20px 20px;max-width:960px;margin:0 auto}
  .ai-pill{display:inline-flex;align-items:center;gap:7px;padding:5px 12px;border-radius:999px;font-size:.75rem;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:#67e8f9;background:rgba(6,182,212,0.12);border:1px solid rgba(34,211,238,0.3);margin-bottom:12px}
  .hero h1{margin:0 0 10px;font-size:2.15rem;letter-spacing:-.025em;color:#fff}
  .hero p{margin:0;color:var(--muted);font-size:1.02rem}
  .submeta{margin-top:10px;font-size:.85rem;color:#67e8f9;letter-spacing:.02em}
  .start-guide{max-width:1240px;width:calc(100% - 48px);margin:8px auto 18px;background:linear-gradient(135deg,rgba(6,182,212,0.09),rgba(99,102,241,0.09));border:1px solid rgba(34,211,238,0.28);border-radius:14px;padding:13px 18px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;font-size:.88rem;color:#e2e8f0}
  .grid{max-width:1240px;width:100%;margin:0 auto;padding:8px 24px 48px;display:grid;grid-template-columns:repeat(auto-fit,minmax(350px,1fr));gap:20px;flex:1}
  .card{background:var(--card);backdrop-filter:blur(12px);border:1px solid var(--border);border-radius:16px;padding:22px;box-shadow:0 8px 30px rgba(0,0,0,0.32);display:flex;flex-direction:column;gap:12px;transition:transform .16s ease,border-color .16s ease,box-shadow .16s ease}
  .card:hover{transform:translateY(-3px);border-color:rgba(34,211,238,0.45);box-shadow:0 14px 36px rgba(6,182,212,0.14)}
  .card-tag{font-size:.7rem;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:#67e8f9}
  .card-head{display:flex;justify-content:space-between;align-items:center;gap:8px}
  .card h2{margin:0;font-size:1.1rem;color:#fff}
  .repo-link{font-size:.78rem;color:var(--muted);text-decoration:none;font-weight:600}
  .repo-link:hover{color:var(--cyan)}
  .desc{margin:0;font-size:.88rem;color:var(--muted);line-height:1.48}
  a.btn{padding:10px 16px;border:none;border-radius:10px;background:linear-gradient(135deg,#06b6d4,#6366f1);color:#fff;font-weight:600;font-size:.86rem;cursor:pointer;text-decoration:none;display:inline-block;text-align:center;box-shadow:0 4px 14px rgba(6,182,212,0.25);transition:opacity .15s,transform .1s}
  a.btn:hover{opacity:.95}
  .bar-wrap{background:#1e293b;border-radius:999px;height:12px;overflow:hidden;border:1px solid rgba(148,163,184,0.18)}
  .bar-fill{background:linear-gradient(90deg,#06b6d4,#6366f1);height:100%}
  .box{background:#090e1f;border:1px solid var(--border);border-radius:10px;padding:12px 13px;font-size:.84rem;line-height:1.45;color:#cbd5e1}
  .badge-ok{display:inline-block;padding:3px 8px;border-radius:6px;background:rgba(16,185,129,0.16);color:#6ee7b7;border:1px solid rgba(16,185,129,0.35);font-weight:600;font-size:.78rem}
  .badge-bad{display:inline-block;padding:3px 8px;border-radius:6px;background:rgba(244,63,94,0.16);color:#fda4af;border:1px solid rgba(244,63,94,0.35);font-weight:600;font-size:.78rem}
  .kpi-mini{display:grid;grid-template-columns:1fr 1fr;gap:8px}
  .kpi-item{background:#090e1f;border:1px solid var(--border);border-radius:10px;padding:10px 12px}
  .kpi-val{font-weight:700;font-size:1.2rem;color:#fff}
  .kpi-lbl{font-size:.75rem;color:var(--muted)}
  .card-foot{margin-top:auto;padding-top:4px;display:flex;justify-content:space-between;align-items:center}
  .hint-mini{font-size:.76rem;color:var(--muted)}
</style>
</head>
<body>
<div class="nav-wrap">
  <nav class="nav">
    <a class="brand" href="/"><span class="dot"></span> AI Engineering Portfolio <span style="font-weight:500;font-size:.8rem;color:var(--muted)">by Nishanth</span></a>
    <div class="nav-links">
      <span class="pill live">Live AI Systems Online</span>
      <a class="pill" href="/docs" target="_blank">API Docs</a>
      <a class="pill" href="https://github.com/Bnishanth67" target="_blank">GitHub</a>
    </div>
  </nav>
</div>

<header class="hero">
  <div class="ai-pill">End-to-End Applied AI &amp; ML Systems</div>
  <h1>AI Engineering Portfolio: 6 Live Projects <span style="font-weight:500;font-size:1rem;color:var(--muted)">by Nishanth</span></h1>
  <p>Real data, verifiable accuracy, adversarial guardrails, and interactive AI demos.</p>
  <div class="submeta">Self-Scraped ML · Production RAG · Multi-Agent Guardrails · LoRA Fine-Tuning · MCP Server · FastAPI + Docker</div>
</header>

<div class="start-guide">
  <div><strong>How to Explore:</strong> Click <strong>Open Full Demo</strong> on any project card below. Each demo includes guided Green (valid) and Red (adversarial/attack) prompts, live Run History, and an architecture flow diagram.</div>
</div>

<main class="grid">
  <section class="card">
    <div class="card-tag">01 · Calibrated Machine Learning</div>
    <div class="card-head">
      <h2>1. NFL Game Winner Predictor</h2>
      <a class="repo-link" href="https://github.com/Bnishanth67/01-sports-match-predictor-ml" target="_blank">Code ↗</a>
    </div>
    <p class="desc">Trained on 1,341 self-scraped NFL games (2022-2026) with zero future data leakage.</p>
    <div class="box">
      <div style="display:flex;justify-content:space-between;font-weight:700;margin-bottom:6px;color:#fff">
        <span>72.6% Chiefs Win</span><span>27.4% Eagles</span>
      </div>
      <div class="bar-wrap"><div class="bar-fill" style="width:72.6%"></div></div>
      <div style="margin-top:6px;color:var(--muted)">Out-of-time test AUC: 0.7091 · Accuracy: 66.5%</div>
    </div>
    <div class="card-foot"><a class="btn" href="/nfl">Open Full Demo →</a><span class="hint-mini">Test matchups &amp; guardrails</span></div>
  </section>

  <section class="card">
    <div class="card-tag">02 · Hybrid RAG + Evaluations</div>
    <div class="card-head">
      <h2>2. Document Q&amp;A with Proof</h2>
      <a class="repo-link" href="https://github.com/Bnishanth67/02-enterprise-doc-rag-evals" target="_blank">Code ↗</a>
    </div>
    <p class="desc">Answers policy questions with exact source citations and side-by-side retrieval evals.</p>
    <div class="box">
      <strong>Sample:</strong> Instant refunds up to $250 need no manager approval. <span class="badge-ok">[KB-03]</span>
    </div>
    <div class="card-foot"><a class="btn" href="/rag">Open Full Demo →</a><span class="hint-mini">Test citations &amp; abstention</span></div>
  </section>

  <section class="card">
    <div class="card-tag">03 · Multi-Agent Supervisor</div>
    <div class="card-head">
      <h2>3. Multi-Step AI Assistant</h2>
      <a class="repo-link" href="https://github.com/Bnishanth67/03-enterprise-ops-multi-agent" target="_blank">Code ↗</a>
    </div>
    <p class="desc">Supervisor coordinates 3 tools with retries, PII redaction, and a hard $0.05 cost cap.</p>
    <div class="box">
      <div>1. Query Database ✓ &nbsp; 2. Check Rules ✓ &nbsp; 3. Escalate P1 ✓</div>
      <div style="margin-top:6px"><span class="badge-ok">Safety &amp; $0.05 Cost Cap Active</span></div>
    </div>
    <div class="card-foot"><a class="btn" href="/agent">Open Full Demo →</a><span class="hint-mini">Test PII &amp; prompt injections</span></div>
  </section>

  <section class="card">
    <div class="card-tag">04 · LoRA Fine-Tuning</div>
    <div class="card-head">
      <h2>4. Fine-Tuned Ticket Sorter (LoRA)</h2>
      <a class="repo-link" href="https://github.com/Bnishanth67/04-support-triage-lora-ft" target="_blank">Code ↗</a>
    </div>
    <p class="desc">Compares an un-tuned base model vs. our LoRA fine-tuned model on messy support tickets.</p>
    <div class="box">
      <div><span class="badge-bad">Before (Base): 0% exact JSON match</span></div>
      <div style="margin-top:6px"><span class="badge-ok">After (LoRA r=8): 100% exact JSON match</span></div>
    </div>
    <div class="card-foot"><a class="btn" href="/lora">Open Full Demo →</a><span class="hint-mini">Compare Before vs After JSON</span></div>
  </section>

  <section class="card">
    <div class="card-tag">05 · Model Context Protocol</div>
    <div class="card-head">
      <h2>5. Safe AI Database Bridge (MCP)</h2>
      <a class="repo-link" href="https://github.com/Bnishanth67/05-warehouse-governance-mcp" target="_blank">Code ↗</a>
    </div>
    <p class="desc">Model Context Protocol server allowing read-only analytics while blocking writes or drops.</p>
    <div class="box">
      <span class="badge-ok">Read Totals: Allowed</span> &nbsp; <span class="badge-bad">Delete Data: Blocked</span>
    </div>
    <div class="card-foot"><a class="btn" href="/mcp">Open Full Demo →</a><span class="hint-mini">Test SELECT vs DROP/DELETE</span></div>
  </section>

  <section class="card">
    <div class="card-tag">06 · FastAPI + Docker + Telemetry</div>
    <div class="card-head">
      <h2>6. Live Public Web App</h2>
      <a class="repo-link" href="https://github.com/Bnishanth67/06-ai-copilot-fastapi-docker" target="_blank">Code ↗</a>
    </div>
    <p class="desc">Containerized FastAPI + Docker product with live pilot-user telemetry and CSAT tracking.</p>
    <div class="kpi-mini">
      <div class="kpi-item"><div class="kpi-val" id="m-users">-</div><div class="kpi-lbl">Active Pilot Users</div></div>
      <div class="kpi-item"><div class="kpi-val" id="m-reqs">-</div><div class="kpi-lbl">Total Queries</div></div>
    </div>
    <div class="card-foot"><a class="btn" href="/telemetry">Open Telemetry →</a><span class="hint-mini">Fire live API + CSAT calls</span></div>
  </section>
</main>
<footer style="text-align:center;padding:18px;color:var(--muted);font-size:.82rem;border-top:1px solid var(--border);background:rgba(5,8,20,0.85)">AI Engineering Portfolio by Nishanth</footer>
<script>
fetch('/api/metrics').then(r=>r.json()).then(d=>{
  document.getElementById('m-users').innerText = d.active_pilot_users;
  document.getElementById('m-reqs').innerText = d.total_requests;
});
</script>
</body></html>"""


def create_app(
    db_path: Path = Path("data/copilot_telemetry.db"),
    rate_limit_per_min: int = 30,
) -> FastAPI:
    app = FastAPI(title="AI Engineering Portfolio Hub", version="2.1.0")
    store = TelemetryStore(db_path=db_path)
    limiter = SlidingWindowRateLimiter(max_requests=rate_limit_per_min, window_seconds=60)

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "service": "ai-copilot-fastapi-docker"}

    @app.get("/", response_class=HTMLResponse)
    def ui() -> str:
        return PORTFOLIO_HTML

    @app.get("/nfl", response_class=HTMLResponse)
    def page_nfl() -> str:
        return render_nfl_page()

    @app.get("/rag", response_class=HTMLResponse)
    def page_rag() -> str:
        return render_rag_page()

    @app.get("/agent", response_class=HTMLResponse)
    def page_agent() -> str:
        return render_agent_page()

    @app.get("/lora", response_class=HTMLResponse)
    def page_lora() -> str:
        return render_lora_page()

    @app.get("/mcp", response_class=HTMLResponse)
    def page_mcp() -> str:
        return render_mcp_page()

    @app.get("/telemetry", response_class=HTMLResponse)
    def page_telemetry() -> str:
        return render_telemetry_page()

    @app.post("/api/ask", response_model=AskResponse)
    def ask(req: AskRequest) -> AskResponse:
        try:
            limiter.check_and_record(req.user_id)
        except RateLimitExceeded as exc:
            raise HTTPException(status_code=429, detail=str(exc))

        t0 = time.perf_counter()
        result = answer_copilot_query(req.query, strategy=req.strategy)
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
            strategy=str(result.get("strategy", req.strategy)),
            hits=list(result.get("hits", [])),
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

    @app.get("/api/telemetry/recent")
    def recent_telemetry() -> list:
        return store.get_recent_logs()

    @app.post("/api/demo/nfl")
    def demo_nfl(req: NFLRequest) -> dict:
        return predict_nfl_demo(req.home, req.away, req.neutral)

    @app.post("/api/demo/agent")
    def demo_agent(req: AgentRequest) -> dict:
        return run_agent_demo(
            req.text, max_cost_usd=req.max_cost_usd, simulate_retry=req.simulate_retry
        )

    @app.post("/api/demo/lora")
    def demo_lora(req: TextRequest) -> dict:
        return run_lora_demo(req.text)

    @app.post("/api/demo/mcp")
    def demo_mcp(req: MCPRequest) -> dict:
        return run_mcp_sql_demo(req.text, method=req.method, tool=req.tool, uri=req.uri)

    return app


app = create_app()
