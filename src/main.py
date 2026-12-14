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
    --bg:#060913;--side:#0a0f1e;--card:#0f172a;--border:rgba(148,163,184,0.16);
    --text:#f8fafc;--muted:#94a3b8;--cyan:#22d3ee;--indigo:#6366f1;--green:#10b981;--red:#f43f5e;
  }
  *{box-sizing:border-box}
  body{
    margin:0;background:var(--bg);color:var(--text);
    font-family:-apple-system,BlinkMacSystemFont,"Inter","Segoe UI",Roboto,sans-serif;
    display:flex;min-height:100vh;
    background-image:
      radial-gradient(circle at 22% 8%, rgba(34,211,238,0.09), transparent 36%),
      radial-gradient(circle at 86% 14%, rgba(99,102,241,0.11), transparent 38%);
  }
  .sidebar{
    width:264px;background:var(--side);border-right:1px solid var(--border);
    padding:20px 16px;display:flex;flex-direction:column;gap:6px;flex-shrink:0;
    position:sticky;top:0;height:100vh;overflow-y:auto;
  }
  .brand{
    font-weight:700;font-size:.98rem;padding:4px 8px 14px;border-bottom:1px solid var(--border);
    margin-bottom:8px;display:flex;align-items:center;gap:10px;text-decoration:none;color:var(--text);
  }
  .brand-sub{font-weight:400;font-size:.75rem;color:var(--muted);margin-top:2px}
  .dot{width:9px;height:9px;border-radius:50%;background:var(--green);box-shadow:0 0 8px var(--green),0 0 0 3px rgba(16,185,129,0.2);flex-shrink:0}
  .nav-sec{font-size:.68rem;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:#64748b;padding:8px 10px 4px}
  .nav-item{
    display:flex;justify-content:space-between;align-items:center;padding:9px 12px;border-radius:10px;
    color:#cbd5e1;text-decoration:none;font-size:.86rem;font-weight:600;border:1px solid transparent;transition:all .15s ease;
  }
  .nav-item:hover{background:rgba(30,41,59,0.72);color:#fff}
  .nav-item.active{
    background:linear-gradient(135deg,rgba(6,182,212,0.18),rgba(99,102,241,0.2));
    border-color:rgba(34,211,238,0.35);color:#fff;
  }
  .nav-tag{font-size:.7rem;font-weight:700;color:#94a3b8;background:rgba(15,23,42,0.8);padding:2px 7px;border-radius:6px;border:1px solid var(--border)}
  .nav-item.active .nav-tag{color:#67e8f9;border-color:rgba(34,211,238,0.35)}
  .side-foot{margin-top:auto;padding-top:14px;border-top:1px solid var(--border);display:flex;flex-direction:column;gap:8px}
  .reach-lbl{font-size:.68rem;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:#67e8f9;padding:0 4px}
  .contact-link{
    display:flex;align-items:center;gap:9px;padding:8px 10px;border-radius:9px;
    background:rgba(15,23,42,0.75);border:1px solid var(--border);
    color:#e2e8f0;text-decoration:none;font-size:.8rem;font-weight:500;transition:border-color .15s,background .15s;
    overflow:hidden;text-overflow:ellipsis;white-space:nowrap;
  }
  .contact-link:hover{border-color:rgba(34,211,238,0.45);background:rgba(30,41,59,0.85);color:#fff}
  .contact-link svg{flex-shrink:0;color:var(--cyan)}
  .profile-box{
    display:flex;align-items:center;gap:10px;padding:10px 8px 4px;margin-top:2px;border-top:1px solid rgba(148,163,184,0.1);
  }
  .avatar{
    width:32px;height:32px;border-radius:9px;background:linear-gradient(135deg,#06b6d4,#6366f1);
    display:flex;align-items:center;justify-content:center;font-weight:700;font-size:.82rem;color:#fff;flex-shrink:0;
  }
  .profile-name{font-size:.86rem;font-weight:700;color:#fff;line-height:1.2}
  .profile-role{font-size:.73rem;color:var(--muted)}
  .workspace{flex:1;display:flex;flex-direction:column;min-width:0}
  .main{flex:1;padding:28px 32px 48px;max-width:1220px;width:100%;margin:0 auto}
  .top-bar{display:flex;justify-content:space-between;align-items:flex-end;flex-wrap:wrap;gap:14px;margin-bottom:22px}
  .kicker{font-size:.72rem;font-weight:700;letter-spacing:.07em;text-transform:uppercase;color:#67e8f9;margin-bottom:6px}
  h1{margin:0;font-size:1.85rem;letter-spacing:-.025em;color:#fff}
  .sub{margin:6px 0 0;color:var(--muted);font-size:.94rem;max-width:660px}
  .top-pills{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
  .pill{padding:6px 12px;border-radius:999px;font-size:.78rem;font-weight:600;border:1px solid var(--border);color:#cbd5e1;text-decoration:none;background:rgba(15,23,42,0.75)}
  .pill.live{background:rgba(16,185,129,0.14);color:#6ee7b7;border-color:rgba(16,185,129,0.35)}
  .bento{display:grid;grid-template-columns:repeat(12,1fr);gap:16px}
  .span-6{grid-column:span 6}.span-4{grid-column:span 4}.span-12{grid-column:span 12}
  .card{
    background:var(--card);border:1px solid var(--border);border-radius:16px;padding:20px;
    display:flex;flex-direction:column;gap:11px;transition:transform .15s,border-color .15s,box-shadow .15s;
  }
  .card:hover{transform:translateY(-2px);border-color:rgba(34,211,238,0.42);box-shadow:0 12px 30px rgba(6,182,212,0.12)}
  .card.featured{background:linear-gradient(135deg,rgba(15,23,42,0.96),rgba(30,41,59,0.74));border-color:rgba(34,211,238,0.3)}
  .card-head{display:flex;justify-content:space-between;align-items:center;gap:8px}
  .lbl{font-size:.71rem;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:#67e8f9}
  .repo-link{font-size:.78rem;color:var(--muted);text-decoration:none;font-weight:600}
  .repo-link:hover{color:var(--cyan)}
  .card h2{margin:0;font-size:1.08rem;color:#fff}
  .desc{margin:0;color:var(--muted);font-size:.86rem;line-height:1.48}
  .box{background:#070b18;border:1px solid var(--border);border-radius:10px;padding:11px 13px;font-size:.83rem;line-height:1.45;color:#cbd5e1}
  .bar-wrap{background:#1e293b;border-radius:999px;height:10px;overflow:hidden;border:1px solid rgba(148,163,184,0.18)}
  .bar-fill{background:linear-gradient(90deg,#06b6d4,#6366f1);height:100%}
  .chip-row{display:flex;gap:7px;flex-wrap:wrap}
  .chip{padding:4px 9px;border-radius:999px;font-size:.75rem;font-weight:600;background:rgba(16,185,129,0.13);color:#6ee7b7;border:1px solid rgba(16,185,129,0.32)}
  .chip.red{background:rgba(244,63,94,0.13);color:#fda4af;border-color:rgba(244,63,94,0.32)}
  .card-foot{margin-top:auto;padding-top:4px;display:flex;justify-content:space-between;align-items:center;gap:10px}
  a.btn{
    display:inline-block;padding:8px 15px;border-radius:9px;
    background:linear-gradient(135deg,#06b6d4,#6366f1);color:#fff;font-weight:600;font-size:.83rem;
    text-decoration:none;box-shadow:0 4px 14px rgba(6,182,212,0.22);
  }
  a.btn:hover{opacity:.94}
  .hint-mini{font-size:.76rem;color:var(--muted)}
  .kpi-mini{display:flex;gap:12px;flex-wrap:wrap}
  .kpi-item{background:#070b18;border:1px solid var(--border);border-radius:10px;padding:9px 14px;min-width:130px}
  .kpi-val{font-weight:700;font-size:1.15rem;color:#fff}
  .kpi-lbl{font-size:.73rem;color:var(--muted)}
  .footer{text-align:center;padding:16px 24px;color:var(--muted);font-size:.8rem;border-top:1px solid var(--border)}
  @media(max-width:980px){.span-6,.span-4{grid-column:span 12}}
  @media(max-width:900px){
    body{flex-direction:column}
    .sidebar{width:100%;height:auto;position:static;border-right:none;border-bottom:1px solid var(--border)}
    .main{padding:20px 18px 36px}
  }
</style>
</head>
<body>
<aside class="sidebar">
  <a class="brand" href="/">
    <span class="dot"></span>
    <div>AI Copilot Hub<div class="brand-sub">by Nishanth</div></div>
  </a>
  <div class="nav-sec">Workspaces</div>
  <a class="nav-item active" href="/"><span>Overview</span><span class="nav-tag">6</span></a>
  <a class="nav-item" href="/nfl"><span>NFL Predictor</span><span class="nav-tag">ML</span></a>
  <a class="nav-item" href="/rag"><span>Hybrid RAG</span><span class="nav-tag">RRF</span></a>
  <a class="nav-item" href="/agent"><span>Multi-Agent</span><span class="nav-tag">SQL</span></a>
  <a class="nav-item" href="/lora"><span>LoRA Triage</span><span class="nav-tag">r=8</span></a>
  <a class="nav-item" href="/mcp"><span>MCP Bridge</span><span class="nav-tag">RPC</span></a>
  <a class="nav-item" href="/telemetry"><span>Telemetry</span><span class="nav-tag">Live</span></a>

  <div class="nav-sec">Resources</div>
  <a class="nav-item" href="/docs" target="_blank"><span>API Docs</span><span class="nav-tag">OpenAPI</span></a>
  <a class="nav-item" href="https://github.com/Bnishanth67" target="_blank"><span>GitHub</span><span class="nav-tag">Repos</span></a>

  <div class="side-foot">
    <div class="reach-lbl">Reach Out</div>
    <a class="contact-link" href="https://www.linkedin.com/in/nishanthb6774" target="_blank" rel="noopener">
      <svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor"><path d="M19 3a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h14m-.5 15.5v-5.3a3.26 3.26 0 0 0-3.26-3.26c-.85 0-1.84.52-2.28 1.3v-1.11h-2.79v8.37h2.79v-4.93c0-.77.62-1.4 1.39-1.4a1.4 1.4 0 0 1 1.4 1.4v4.93h2.75M6.88 8.56a1.68 1.68 0 0 0 1.68-1.68c0-.93-.75-1.69-1.68-1.69a1.69 1.69 0 0 0-1.69 1.69c0 .93.76 1.68 1.69 1.68m1.39 9.94v-8.37H5.5v8.37h2.77z"/></svg>
      <span>LinkedIn</span>
    </a>
    <a class="contact-link" href="mailto:bnishanth67@gmail.com">
      <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/></svg>
      <span>bnishanth67@gmail.com</span>
    </a>
    <div class="profile-box">
      <div class="avatar">NB</div>
      <div>
        <div class="profile-name">Nishanth</div>
        <div class="profile-role">Applied AI &amp; ML Engineer</div>
      </div>
    </div>
  </div>
</aside>

<div class="workspace">
  <main class="main">
    <div class="top-bar">
      <div>
        <div class="kicker">Bento Command Deck · End-to-End Applied AI &amp; ML Systems</div>
        <h1>AI Engineering Portfolio <span style="font-weight:400;font-size:1rem;color:var(--muted)">by Nishanth</span></h1>
        <p class="sub">Real data, verifiable benchmarks, adversarial guardrails, and interactive FastAPI demos. Pick any card or sidebar tab to test live.</p>
      </div>
      <div class="top-pills">
        <span class="pill live">All 6 CI Pipelines Passing</span>
      </div>
    </div>

    <div class="bento">
      <section class="card featured span-6">
        <div class="card-head">
          <span class="lbl">Featured · Calibrated ML</span>
          <a class="repo-link" href="https://github.com/Bnishanth67/01-sports-match-predictor-ml" target="_blank">Code ↗</a>
        </div>
        <h2>NFL Game Winner Predictor (32 Teams)</h2>
        <p class="desc">Trained on 1,341 self-scraped NFL games (2022-2026) with zero future data leakage and live Calibrated Random Forest inference.</p>
        <div class="box">
          <div style="display:flex;justify-content:space-between;font-weight:700;margin-bottom:6px;color:#fff">
            <span>72.6% Chiefs Win</span><span>27.4% Eagles</span>
          </div>
          <div class="bar-wrap"><div class="bar-fill" style="width:72.6%"></div></div>
          <div style="margin-top:6px;color:var(--muted)">Out-of-time test AUC: 0.7091 · Accuracy: 66.5%</div>
        </div>
        <div class="card-foot"><a class="btn" href="/nfl">Launch /nfl Demo →</a><span class="hint-mini">Test 32 teams &amp; guardrails</span></div>
      </section>

      <section class="card featured span-6">
        <div class="card-head">
          <span class="lbl">Featured · Hybrid RAG + Evals</span>
          <a class="repo-link" href="https://github.com/Bnishanth67/02-enterprise-doc-rag-evals" target="_blank">Code ↗</a>
        </div>
        <h2>Document Q&amp;A with Proof (19 Chunks)</h2>
        <p class="desc">Live Hybrid RRF vs. BM25 retrieval switcher across 24 golden &amp; synonym queries (1.0000 Recall@3) with strict abstention.</p>
        <div class="box">
          <strong>Sample:</strong> Instant refunds up to $250 need no manager approval.
        </div>
        <div class="chip-row"><span class="chip">[KB-03] Verified</span><span class="chip red">Off-Topic Abstained</span></div>
        <div class="card-foot"><a class="btn" href="/rag">Launch /rag Demo →</a><span class="hint-mini">Compare RRF vs BM25</span></div>
      </section>

      <section class="card span-4">
        <div class="card-head">
          <span class="lbl">Multi-Agent</span>
          <a class="repo-link" href="https://github.com/Bnishanth67/03-enterprise-ops-multi-agent" target="_blank">Code ↗</a>
        </div>
        <h2>Multi-Step AI Assistant</h2>
        <p class="desc">Dynamic intent routing, PII redaction, 2x DB retry simulator, and a hard $0.05 cost cap.</p>
        <div class="chip-row"><span class="chip">16/16 Evals</span><span class="chip red">Injection Blocked</span></div>
        <div class="card-foot"><a class="btn" href="/agent">Open /agent →</a></div>
      </section>

      <section class="card span-4">
        <div class="card-head">
          <span class="lbl">LoRA r=8</span>
          <a class="repo-link" href="https://github.com/Bnishanth67/04-support-triage-lora-ft" target="_blank">Code ↗</a>
        </div>
        <h2>Ticket Sorter (LoRA)</h2>
        <p class="desc">Exported rank-8 LoRA JSON adapter lifting exact JSON match from 0% to 100%.</p>
        <div class="chip-row"><span class="chip red">Base: 0%</span><span class="chip">LoRA: 100%</span></div>
        <div class="card-foot"><a class="btn" href="/lora">Open /lora →</a></div>
      </section>

      <section class="card span-4">
        <div class="card-head">
          <span class="lbl">MCP Bridge</span>
          <a class="repo-link" href="https://github.com/Bnishanth67/05-warehouse-governance-mcp" target="_blank">Code ↗</a>
        </div>
        <h2>Safe DB Bridge (MCP)</h2>
        <p class="desc">JSON-RPC 2.0 MCP server with live SQL, tools/call, resources/read, and DDL blocking.</p>
        <div class="chip-row"><span class="chip">15/15 Evals</span><span class="chip red">DROP Blocked</span></div>
        <div class="card-foot"><a class="btn" href="/mcp">Open /mcp →</a></div>
      </section>

      <section class="card span-12" style="flex-direction:row;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:16px">
        <div style="flex:1;min-width:260px">
          <div class="card-head" style="justify-content:flex-start;gap:12px">
            <span class="lbl">FastAPI + Docker + SQLite</span>
            <a class="repo-link" href="https://github.com/Bnishanth67/06-ai-copilot-fastapi-docker" target="_blank">Code ↗</a>
          </div>
          <h2 style="margin-top:4px">Live Public Web App &amp; Pilot Telemetry</h2>
          <p class="desc" style="margin-top:4px">Containerized FastAPI + Docker product with SQLite pilot telemetry, CSAT feedback, and 30 req/min rate limiting.</p>
        </div>
        <div class="kpi-mini">
          <div class="kpi-item"><div class="kpi-val" id="m-users">-</div><div class="kpi-lbl">Active Pilot Users</div></div>
          <div class="kpi-item"><div class="kpi-val" id="m-reqs">-</div><div class="kpi-lbl">Total Queries</div></div>
        </div>
        <a class="btn" href="/telemetry">Open /telemetry →</a>
      </section>
    </div>
  </main>
  <footer class="footer">AI Engineering Portfolio by Nishanth</footer>
</div>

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
