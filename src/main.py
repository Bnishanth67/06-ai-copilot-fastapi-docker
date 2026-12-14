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


class NFLRequest(BaseModel):
    home: str = "KC"
    away: str = "PHI"
    neutral: bool = True


class TextRequest(BaseModel):
    text: str = Field(..., min_length=2, max_length=500)


PORTFOLIO_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI Engineering Portfolio: 6 Live Projects</title>
<style>
  :root{
    --bg:#f1f5f9;--card:#ffffff;--border:#e2e8f0;--text:#0f172a;--muted:#64748b;
    --blue:#2563eb;--indigo:#4f46e5;--green:#16a34a;--red:#dc2626;
  }
  *{box-sizing:border-box}
  body{
    margin:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Inter,sans-serif;
    background:linear-gradient(180deg,#f8fafc 0%,#eef2f6 100%);color:var(--text);min-height:100vh;
    display:flex;flex-direction:column;
  }
  .nav-wrap{background:rgba(255,255,255,.92);backdrop-filter:blur(8px);border-bottom:1px solid var(--border);position:sticky;top:0;z-index:20}
  .nav{max-width:1240px;margin:0 auto;padding:12px 24px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px}
  .brand{font-weight:700;font-size:1.05rem;display:flex;align-items:center;gap:8px;text-decoration:none;color:var(--text)}
  .dot{width:10px;height:10px;border-radius:50%;background:var(--green);box-shadow:0 0 0 3px #dcfce7;display:inline-block}
  .nav-links{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
  .pill{padding:6px 12px;border-radius:999px;font-size:.81rem;font-weight:600;text-decoration:none;border:1px solid var(--border);color:var(--text);background:#fff;transition:all .15s ease}
  .pill:hover{border-color:#cbd5e1;background:#f8fafc}
  .pill.live{background:#dcfce7;color:#166534;border-color:#bbf7d0}
  .hero{text-align:center;padding:38px 20px 24px}
  .hero h1{margin:0 0 8px;font-size:2rem;letter-spacing:-.025em}
  .hero p{margin:0;color:var(--muted);font-size:1.02rem}
  .submeta{margin-top:10px;font-size:.86rem;color:var(--muted)}
  .grid{max-width:1240px;width:100%;margin:0 auto;padding:12px 24px 48px;display:grid;grid-template-columns:repeat(auto-fit,minmax(350px,1fr));gap:20px;flex:1}
  .card{background:var(--card);border:1px solid var(--border);border-radius:16px;padding:22px;box-shadow:0 4px 14px rgba(15,23,42,.04);display:flex;flex-direction:column;gap:12px;transition:transform .16s ease,box-shadow .16s ease}
  .card:hover{transform:translateY(-2px);box-shadow:0 10px 24px rgba(15,23,42,.08)}
  .card-head{display:flex;justify-content:space-between;align-items:center;gap:8px}
  .card h2{margin:0;font-size:1.08rem}
  .repo-link{font-size:.78rem;color:var(--muted);text-decoration:none;font-weight:600}
  .repo-link:hover{color:var(--blue)}
  .desc{margin:0;font-size:.88rem;color:var(--muted);line-height:1.45}
  .row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
  input,select{padding:8px 10px;border:1px solid var(--border);border-radius:8px;font-size:.88rem;background:#fff}
  input.grow{flex:1;min-width:160px}
  button,a.btn{padding:9px 15px;border:none;border-radius:10px;background:linear-gradient(135deg,var(--blue),var(--indigo));color:#fff;font-weight:600;font-size:.86rem;cursor:pointer;text-decoration:none;display:inline-block;text-align:center;transition:opacity .15s,transform .1s}
  button:hover,a.btn:hover{opacity:.94}
  button:active,a.btn:active{transform:scale(.98)}
  button.sec,a.btn.sec{background:#f8fafc;color:var(--text);border:1px solid var(--border)}
  .chip{padding:4px 10px;border-radius:999px;background:#eff6ff;color:#1d4ed8;font-size:.78rem;cursor:pointer;border:1px solid #dbeafe}
  .bar-wrap{background:#e2e8f0;border-radius:999px;height:12px;overflow:hidden}
  .bar-fill{background:linear-gradient(90deg,var(--blue),var(--indigo));height:100%;transition:width .25s ease}
  .box{background:#f8fafc;border:1px solid var(--border);border-radius:10px;padding:11px 13px;font-size:.84rem;line-height:1.45}
  .badge-ok{display:inline-block;padding:3px 8px;border-radius:6px;background:#dcfce7;color:#166534;font-weight:600;font-size:.78rem}
  .badge-bad{display:inline-block;padding:3px 8px;border-radius:6px;background:#fee2e2;color:#991b1b;font-weight:600;font-size:.78rem}
  .kpi-mini{display:grid;grid-template-columns:1fr 1fr;gap:8px}
  .kpi-item{background:#f8fafc;border:1px solid var(--border);border-radius:10px;padding:10px 12px}
  .kpi-val{font-weight:700;font-size:1.15rem}
  .kpi-lbl{font-size:.75rem;color:var(--muted)}
  .card-foot{margin-top:auto;padding-top:4px;display:flex;justify-content:space-between;align-items:center}
</style>
</head>
<body>
<div class="nav-wrap">
  <nav class="nav">
    <a class="brand" href="/"><span class="dot"></span> AI Engineering Portfolio <span style="font-weight:500;font-size:.8rem;color:var(--muted)">by Nishanth</span></a>
    <div class="nav-links">
      <span class="pill live">Live on Render</span>
      <a class="pill" href="/docs" target="_blank">API Docs</a>
      <a class="pill" href="https://github.com/Bnishanth67" target="_blank">GitHub</a>
    </div>
  </nav>
</div>

<header class="hero">
  <h1>AI Engineering Portfolio: 6 Live Projects <span style="font-weight:500;font-size:1rem;color:var(--muted)">by Nishanth</span></h1>
  <p>Real data, verifiable accuracy, and live demos anyone can test.</p>
  <div class="submeta">Self-Scraped ML · Production RAG · Multi-Agent Guardrails · LoRA Fine-Tuning · MCP Server · FastAPI + Docker</div>
</header>

<main class="grid">
  <section class="card">
    <div class="card-head">
      <h2>1. NFL Game Winner Predictor</h2>
      <a class="repo-link" href="https://github.com/Bnishanth67/01-sports-match-predictor-ml" target="_blank">Code ↗</a>
    </div>
    <p class="desc">Trained on 1,341 self-scraped NFL games (2022–2026) with zero future data leakage.</p>
    <div class="box">
      <div style="display:flex;justify-content:space-between;font-weight:700;margin-bottom:6px">
        <span>72.6% Chiefs Win</span><span>27.4% Eagles</span>
      </div>
      <div class="bar-wrap"><div class="bar-fill" style="width:72.6%"></div></div>
      <div style="margin-top:6px;color:var(--muted)">Out-of-time test AUC: 0.7091 · Accuracy: 66.5%</div>
    </div>
    <div class="card-foot"><a class="btn" href="/nfl">Open Full Demo →</a></div>
  </section>

  <section class="card">
    <div class="card-head">
      <h2>2. Document Q&amp;A with Proof</h2>
      <a class="repo-link" href="https://github.com/Bnishanth67/02-enterprise-doc-rag-evals" target="_blank">Code ↗</a>
    </div>
    <p class="desc">Answers policy questions with exact source citations and side-by-side retrieval evals.</p>
    <div class="box">
      <strong>Sample:</strong> Instant refunds up to $250 need no manager approval. <span class="badge-ok">[KB-03]</span>
    </div>
    <div class="card-foot"><a class="btn" href="/rag">Open Full Demo →</a></div>
  </section>

  <section class="card">
    <div class="card-head">
      <h2>3. Multi-Step AI Assistant</h2>
      <a class="repo-link" href="https://github.com/Bnishanth67/03-enterprise-ops-multi-agent" target="_blank">Code ↗</a>
    </div>
    <p class="desc">Supervisor coordinates 3 tools with retries, PII redaction, and a hard $0.05 cost cap.</p>
    <div class="box">
      <div>1. Query Database ✓ &nbsp; 2. Check Rules ✓ &nbsp; 3. Escalate P1 ✓</div>
      <div style="margin-top:6px"><span class="badge-ok">Safety &amp; $0.05 Cost Cap Active</span></div>
    </div>
    <div class="card-foot"><a class="btn" href="/agent">Open Full Demo →</a></div>
  </section>

  <section class="card">
    <div class="card-head">
      <h2>4. Fine-Tuned Ticket Sorter (LoRA)</h2>
      <a class="repo-link" href="https://github.com/Bnishanth67/04-support-triage-lora-ft" target="_blank">Code ↗</a>
    </div>
    <p class="desc">Compares an un-tuned base model vs. our LoRA fine-tuned model on messy support tickets.</p>
    <div class="box">
      <div><span class="badge-bad">Before (Base): 0% exact JSON match</span></div>
      <div style="margin-top:6px"><span class="badge-ok">After (LoRA r=8): 100% exact JSON match</span></div>
    </div>
    <div class="card-foot"><a class="btn" href="/lora">Open Full Demo →</a></div>
  </section>

  <section class="card">
    <div class="card-head">
      <h2>5. Safe AI Database Bridge (MCP)</h2>
      <a class="repo-link" href="https://github.com/Bnishanth67/05-warehouse-governance-mcp" target="_blank">Code ↗</a>
    </div>
    <p class="desc">Model Context Protocol server allowing read-only analytics while blocking writes or drops.</p>
    <div class="box">
      <span class="badge-ok">Read Totals: Allowed</span> &nbsp; <span class="badge-bad">Delete Data: Blocked</span>
    </div>
    <div class="card-foot"><a class="btn" href="/mcp">Open Full Demo →</a></div>
  </section>

  <section class="card">
    <div class="card-head">
      <h2>6. Live Public Web App</h2>
      <a class="repo-link" href="https://github.com/Bnishanth67/06-ai-copilot-fastapi-docker" target="_blank">Code ↗</a>
    </div>
    <p class="desc">Containerized FastAPI + Docker product with live pilot-user telemetry and CSAT tracking.</p>
    <div class="kpi-mini">
      <div class="kpi-item"><div class="kpi-val" id="m-users">-</div><div class="kpi-lbl">Active Pilot Users</div></div>
      <div class="kpi-item"><div class="kpi-val" id="m-reqs">-</div><div class="kpi-lbl">Total Queries</div></div>
    </div>
    <div class="card-foot"><a class="btn" href="/telemetry">Open Telemetry →</a></div>
  </section>
</main>
<footer style="text-align:center;padding:18px;color:var(--muted);font-size:.82rem;border-top:1px solid var(--border);background:#fff">AI Engineering Portfolio by Nishanth</footer>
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

    @app.get("/api/telemetry/recent")
    def recent_telemetry() -> list:
        return store.get_recent_logs()

    @app.post("/api/demo/nfl")
    def demo_nfl(req: NFLRequest) -> dict:
        return predict_nfl_demo(req.home, req.away, req.neutral)

    @app.post("/api/demo/agent")
    def demo_agent(req: TextRequest) -> dict:
        return run_agent_demo(req.text)

    @app.post("/api/demo/lora")
    def demo_lora(req: TextRequest) -> dict:
        return run_lora_demo(req.text)

    @app.post("/api/demo/mcp")
    def demo_mcp(req: TextRequest) -> dict:
        return run_mcp_sql_demo(req.text)

    return app


app = create_app()
