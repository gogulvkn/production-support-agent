---
title: Production Support Agent
emoji: 🎧
sdk: gradio
sdk_version: 6.0.0
app_file: app.py
short_description: "FastAPI + DB + tests: production support agent"
license: mit
---

# Production Support Agent

FastAPI, PostgreSQL, Docker and GitHub Actions. RAG, tool calling, human-approved refunds and escalation.

**Live demo:** https://production-support-agent.onrender.com (free plan: the first load after a quiet period takes about a minute)
**API docs:** https://production-support-agent.onrender.com/docs
**Demo video:** [Watch the 2-minute demo on YouTube](https://www.youtube.com/watch?v=pZ9xd46sOfs)
[![Production Support Agent demo](https://img.youtube.com/vi/pZ9xd46sOfs/hqdefault.jpg)](https://www.youtube.com/watch?v=pZ9xd46sOfs)

The [customer support agent](https://github.com/gogulvkn/customer-support-agent) rebuilt as a deployable service: REST API, persistent database, containers, tests and CI. The agent logic (RAG knowledge base, tool calling, human-approved refunds, escalation) comes from the demo project. This repo adds what it takes to run it for real.

## What's new compared with the demo
| Demo | Production version |
|---|---|
| Single Gradio script | FastAPI service; Gradio is a thin client of the API |
| State in memory, lost on restart | SQLAlchemy + PostgreSQL (SQLite for local dev) |
| Run by hand | `docker compose up` (db + api + ui) |
| No visibility | Structured logs, per-chat latency and tool usage, `/metrics` |
| Manual testing | pytest suite + GitHub Actions CI + eval gate |
| Tool-call checks only | Eval also checks reply text and multi-turn conversations |
| Open human queue | `X-API-Key` protection on admin endpoints |

## Features
- **RAG knowledge base:** FAQ, returns, shipping, warranty and account docs in ChromaDB (MiniLM embeddings), with a retrieval confidence check.
- **Tool calling:** `search_kb`, `check_order_status`, `create_ticket`, `process_refund`, `escalate_to_human`.
- **Human-approved refunds:** a refund is validated (delivered, within 30 days) and queued. A human approves or rejects it.
- **Escalation:** angry, sensitive (legal, fraud, safety, hacked account) or human-requested messages go to a person with a 3-line summary.
- **Fallbacks:** malformed tool calls are retried once, then handed off. The step limit ends in a handoff. A Groq rate limit returns a polite "we're busy" reply instead of an error.

## Architecture
```
Gradio UI ──HTTP──► FastAPI ──► agent (triage → tool-calling loop) ──► Groq LLM
                       │                 │
                       │                 ├─ search_kb ──► ChromaDB (MiniLM)
                       ▼                 └─ tools ──────► PostgreSQL
                   /metrics, logs                        orders, tickets, refunds,
                                                         escalations, chat_logs
```

## API
| Method | Path | Purpose |
|---|---|---|
| POST | `/chat` | Send a message (+ optional history), get reply, tool calls, latency |
| GET | `/health` | Liveness check |
| GET | `/refunds` | List refund requests (admin) |
| POST | `/refunds/{id}/approve` or `/reject` | Human decision on a refund (admin) |
| GET | `/escalations`, POST `/escalations/{id}/resolve` | Handoff queue (admin) |
| GET | `/tickets` | Support tickets (admin) |
| GET | `/metrics` | Chats, escalation rate, avg latency, tool usage, pending refunds (admin) |

Interactive docs at `/docs`. Admin endpoints require the `X-API-Key` header when `ADMIN_API_KEY` is set.

Example:
```
curl -X POST http://127.0.0.1:8000/chat -H "Content-Type: application/json" \
  -d '{"message": "Where is my order ORD-1002?", "history": []}'
```

## Run locally (no Docker)
Use a virtual environment so the project's packages stay separate from your other projects.

```
python -m venv venv
venv\Scripts\activate               # Windows cmd (Mac/Linux: source venv/bin/activate)
pip install -r requirements.txt
set GROQ_API_KEY=your_key            # Windows cmd (export on Mac/Linux)
uvicorn main:app --reload            # API on http://127.0.0.1:8000, uses SQLite by default
```

In a second terminal, activate the same environment and start the UI:

```
venv\Scripts\activate
set GROQ_API_KEY=your_key
python ui.py                         # UI on http://localhost:7860
```

Keep both terminals open while you use the app. Run `deactivate` to leave the environment. Next time, skip `python -m venv venv` and `pip install`, and only run `venv\Scripts\activate`.

Or run the API and the UI together in one process, the way the hosted version does:

```
python app.py                        # UI at http://localhost:7860, API docs at /docs
```

Point at Postgres by setting `DATABASE_URL=postgresql+psycopg2://user:pass@host:5432/db`.

## Run with Docker
```
cp .env.example .env          # set GROQ_API_KEY and ADMIN_API_KEY
docker compose up --build
```
- API: http://localhost:8000/docs
- UI: http://localhost:7860

## Deploy on Render
The live demo runs on Render's free plan as a Docker web service.
1. Push the repo to GitHub.
2. In Render, create a **Web Service**, connect the repo and choose **Docker**.
3. Set the Docker command to `python app.py` (serves the UI at `/` and the API at `/chat`, `/docs`).
4. Add the environment variables `GROQ_API_KEY` and, optionally, `ADMIN_API_KEY` and `DATABASE_URL`.

Free-plan notes: the service sleeps after about 15 minutes without traffic and takes about a minute to wake. Without `DATABASE_URL`, data lives in a local SQLite file that resets on restart. For persistent data, attach a Postgres database and set `DATABASE_URL`.

## Run on Hugging Face Spaces
`app.py` runs the API and the UI in one process (the UI is mounted at `/`, the API keeps `/chat`, `/docs`, etc.), so the whole service fits in a Gradio Space.
1. Create a Gradio Space and push this repo to it.
2. Add `GROQ_API_KEY` as a Space secret.
3. Set `sdk_version` in the header above to your Gradio version.

Do not commit large files (demo videos over 10 MB are rejected by Hugging Face).

## Tests and CI
```
venv\Scripts\activate               # the same virtual environment (Mac/Linux: source venv/bin/activate)
pip install -r requirements-ci.txt
pytest -q
```
13 tests cover refund eligibility rules, approval flow, persistence, metrics and API key protection. The LLM and embeddings are not needed for them, so CI is fast.

GitHub Actions runs the tests on every push and pull request. A manual workflow (Actions → CI → Run workflow) runs the 33-case LLM eval and fails if the pass rate drops below 90%. Add a `GROQ_API_KEY` repository secret for it.

## Evaluation
```
python eval/run_eval.py
```

33 test conversations (`eval/cases.json`). Each case can check:
- which tools were called (`expect_tools`, `forbid_tools`),
- whether the conversation escalated (`escalate`),
- the reply text (`expect_text`, `forbid_text`),
- multi-turn context (`history`).

| Run | Cases passed | Tool-call accuracy | Reply checks | Escalation precision | Escalation recall |
|---|---|---|---|---|---|
| Baseline (26 cases) | 25/26 | 25/26 | n/a | 0.88 | 1.00 |
| Tuned prompts (33 cases) | 33/33 | 33/33 | 4/4 | 1.00 | 1.00 |

### Bugs the eval found
| Bug | Fix |
|---|---|
| Tried to refund a cancelled order (code validation blocked it, the prompt was too loose) | Prompt requires `delivered` and 30 days or less before calling `process_refund` |
| Answerable question escalated (retrieval score below threshold) | `MIN_SCORE` lowered from 0.35 to 0.25, with an out-of-scope case as a guard |
| Bug report escalated instead of ticketed | Product problems get a ticket, other low-confidence cases escalate |
| Cancellation of a shipped order opened a ticket | Cancellation rule: check the order, only `processing` orders can be cancelled |
| Model sent `null` for an optional field and the API rejected the call | Schema allows null; malformed tool calls retry once, then hand off |
| Agent invented a shipping date and asked for an order ID already given | Prompt: report only tool facts, reuse order IDs from the conversation |
| Agent offered photo attachments the system does not support | Prompt: after `create_ticket`, give the ticket ID only and never ask for files |
| Greetings got "I'm not sure what you're looking for" | Prompt: reply to greetings and thanks with one friendly sentence |
| Reply check failed because the model wrote a non-breaking hyphen in a tracking number | The eval normalises hyphen variants before comparing text |

The reply-text and multi-turn bugs were caught only after adding those checks. Tool-call accuracy alone had been passing.

The cases are self-written and were used while tuning prompts, so treat them as regression tests, not a held-out benchmark.

## Project structure
```
main.py        FastAPI app and endpoints
agent.py       triage, agent loop, system prompt, fallbacks
tools.py       tools and JSON schemas
kb.py          knowledge base retrieval (lazy-loaded)
store.py       SQLAlchemy models and queries
ui.py          Gradio client of the API
app.py         single-process entry point (Render and Hugging Face Spaces)
tests/         pytest suite
eval/          cases.json and run_eval.py
data/          knowledge base docs and sample orders
Dockerfile, docker-compose.yml, .github/workflows/ci.yml
```

## Limitations and next steps
- No authentication for customers; admin protection is a single shared key.
- The retrieval index is rebuilt in memory at startup, which is why the first load is slow (fine for a small KB; use a persistent vector store for large ones).
- Add a `/chat` rate limit, customer notifications on refund approval and a held-out eval set.

## Stack
Python, FastAPI, SQLAlchemy, PostgreSQL, Docker, GitHub Actions, Groq (`openai/gpt-oss-20b`), ChromaDB, sentence-transformers, Gradio.

## License
MIT
