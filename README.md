# Enterprise AI Copilot (FastAPI + Docker)

Containerized 6-project Applied AI & ML Workbench built with FastAPI, Docker, sliding-window rate limiting, SQLite session telemetry/CSAT tracking, and Render Blueprint deployment (`render.yaml`).

## Live Routes & Demo Pages
- `GET /`: Enterprise AI Copilot overview linking all 6 interactive prototypes and GitHub repos
- `GET /nfl`: **NFL Game Winner Predictor** (32-team live Calibrated Random Forest JSON model, 5-model benchmark, Top 5 feature importances)
- `GET /rag`: **Hybrid Search Q&A Prototype** (19 section-aware chunks, Hybrid RRF vs. BM25 switcher, citation & abstention gate)
- `GET /agent`: **Rule-Based Ops Workflow Router** (keyword intent routing, regex PII redaction, retry simulator, simulated `$0.05` budget cap, 16-case benchmark)
- `GET /classifier`: **Support Ticket Text Classifier** (TF-IDF + random projection + logistic regression JSON model, per-field confidence scores, 60-ticket synthetic template benchmark)
- `GET /mcp`: **Safe AI Database Bridge (MCP)** (live read-only SQLite + `tools/call` / `resources/read` + Raw JSON-RPC 2.0 Inspector)
- `GET /telemetry`: **FastAPI Telemetry & Rate Limiter** (SQLite KPIs, Thumbs-Up/Down CSAT, recent requests log, HTTP 429 burst tester)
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
