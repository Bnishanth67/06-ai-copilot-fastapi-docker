# AI Engineering Portfolio Hub (FastAPI + Docker)

Containerized 6-project AI Engineering Portfolio Hub built with FastAPI, Docker, sliding-window rate limiting, SQLite pilot-user telemetry/CSAT tracking, and Render Blueprint deployment (`render.yaml` + 14-minute `keep-warm.yml`).

## Live Routes & Demo Pages
- `GET /`: AI Command-Center overview linking all 6 live demos and GitHub repos
- `GET /nfl`: **1. NFL Game Winner Predictor** (32-team live Calibrated RF JSON model, 5-model benchmark, Top 5 feature importances)
- `GET /rag`: **2. Document Q&A with Proof** (19 section-aware chunks, Hybrid RRF vs. BM25 switcher, citation & abstention gate)
- `GET /agent`: **3. Multi-Step AI Assistant** (dynamic intent routing, PII redaction, retry simulator, `$0.05` budget cap, 16-case benchmark)
- `GET /lora`: **4. Fine-Tuned Ticket Sorter** (exported LoRA `r=8` JSON adapter, per-field confidence scores, 60-ticket benchmark)
- `GET /mcp`: **5. Safe AI Database Bridge** (live read-only SQLite + `tools/call` / `resources/read` + Raw JSON-RPC 2.0 Inspector)
- `GET /telemetry`: **6. Live Pilot Telemetry** (SQLite KPIs, Thumbs-Up/Down CSAT, recent requests log, HTTP 429 burst tester)
- `GET /health`: Docker/Render health check

## Run Locally or with Docker
```bash
# Local
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn src.main:app --reload --port 8000
pytest -v

# Docker
docker compose up --build
```
