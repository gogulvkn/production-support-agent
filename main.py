"""FastAPI service around the support agent."""
import logging
import os
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

import agent
import store
import threading
import kb

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("support")


@asynccontextmanager
async def lifespan(_):
    store.init_db()
    threading.Thread(target=kb.warmup, daemon=True).start()  # load the model in the background
    yield


app = FastAPI(title="Support Agent API", version="1.0", lifespan=lifespan)


def admin(x_api_key: str = Header(default="")):
    """Human-queue endpoints need X-API-Key when ADMIN_API_KEY is set."""
    key = os.getenv("ADMIN_API_KEY")
    if key and x_api_key != key:
        raise HTTPException(401, "Invalid API key")


class Msg(BaseModel):
    role: str
    content: str


class ChatIn(BaseModel):
    message: str
    history: list[Msg] = []


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/chat")
def chat(body: ChatIn):
    t0 = time.perf_counter()
    out = agent.run(body.message, [m.model_dump() for m in body.history])
    ms = int((time.perf_counter() - t0) * 1000)
    store.log_chat(body.message, out["reply"], out["tool_calls"], out["escalated"], ms)
    log.info("chat tools=%s escalated=%s latency_ms=%d", out["tool_calls"], out["escalated"], ms)
    return {**out, "latency_ms": ms}


@app.get("/refunds", dependencies=[Depends(admin)])
def refunds():
    return store.list_refunds()


def _decide(refund_id, approve):
    r = store.decide_refund(refund_id, approve)
    if not r:
        raise HTTPException(404, "Refund not found or already decided")
    return r


@app.post("/refunds/{refund_id}/approve", dependencies=[Depends(admin)])
def approve_refund(refund_id: str):
    return _decide(refund_id, True)


@app.post("/refunds/{refund_id}/reject", dependencies=[Depends(admin)])
def reject_refund(refund_id: str):
    return _decide(refund_id, False)


@app.get("/escalations", dependencies=[Depends(admin)])
def escalations():
    return store.list_escalations()


@app.post("/escalations/{esc_id}/resolve", dependencies=[Depends(admin)])
def resolve(esc_id: str):
    e = store.resolve_escalation(esc_id)
    if not e:
        raise HTTPException(404, "Escalation not found")
    return e


@app.get("/tickets", dependencies=[Depends(admin)])
def tickets():
    return store.list_tickets()


@app.get("/metrics", dependencies=[Depends(admin)])
def metrics():
    return store.metrics()
