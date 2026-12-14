# AI Copilot (End-to-End FastAPI + Docker Product)

Containerized AI Operations Copilot built with FastAPI, Docker, sliding-window rate limiting, SQLite pilot-user telemetry/CSAT tracking, and one-click Render deployment (`render.yaml`).

## Endpoints
- `GET /` — Interactive web UI for pilot users
- `GET /health` — Docker/Render health check
- `POST /api/ask` — Rate-limited Q&A with policy citations and latency/cost logging
- `POST /api/feedback` — Pilot user thumbs-up/down CSAT logging
- `GET /api/metrics` — Active pilot users, request count, avg latency, cost, and helpful rate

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
