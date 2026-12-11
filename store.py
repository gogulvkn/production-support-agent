"""Database layer. SQLite by default, PostgreSQL via DATABASE_URL."""
import json
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import (JSON, Boolean, Column, DateTime, Float, Integer, String,
                        Text, create_engine, func, select)
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./support.db")

if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg2://", 1)
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg2://", 1)

engine = create_engine(
    DATABASE_URL, pool_pre_ping=True,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
Base = declarative_base()


def _now():
    return datetime.now(timezone.utc)


class Order(Base):
    __tablename__ = "orders"
    order_id = Column(String(20), primary_key=True)
    customer = Column(String(100))
    items = Column(JSON)
    status = Column(String(20))
    total = Column(Float)
    tracking = Column(String(40), nullable=True)
    eta = Column(String(40), nullable=True)
    delivered_days_ago = Column(Integer, nullable=True)


class _Public:
    """Rows get a public id such as TCK-0001 built from the integer primary key."""
    PREFIX = ""

    def as_dict(self):
        d = {c.name: getattr(self, c.name) for c in self.__table__.columns}
        d["id"] = f"{self.PREFIX}-{d.pop('pk'):04d}"
        if d.get("created_at"):
            d["created_at"] = d["created_at"].isoformat()
        return d


class Ticket(_Public, Base):
    __tablename__ = "tickets"
    PREFIX = "TCK"
    pk = Column(Integer, primary_key=True)
    issue = Column(Text)
    order_id = Column(String(20), nullable=True)
    status = Column(String(20), default="open")
    created_at = Column(DateTime(timezone=True), default=_now)


class Refund(_Public, Base):
    __tablename__ = "refunds"
    PREFIX = "RFD"
    pk = Column(Integer, primary_key=True)
    order_id = Column(String(20))
    amount = Column(Float)
    reason = Column(Text)
    status = Column(String(20), default="pending_approval")
    created_at = Column(DateTime(timezone=True), default=_now)


class Escalation(_Public, Base):
    __tablename__ = "escalations"
    PREFIX = "ESC"
    pk = Column(Integer, primary_key=True)
    reason = Column(String(60))
    summary = Column(Text)
    status = Column(String(20), default="open")
    created_at = Column(DateTime(timezone=True), default=_now)


class ChatLog(Base):
    __tablename__ = "chat_logs"
    pk = Column(Integer, primary_key=True)
    message = Column(Text)
    reply = Column(Text)
    tool_calls = Column(JSON)
    escalated = Column(Boolean, default=False)
    latency_ms = Column(Integer)
    created_at = Column(DateTime(timezone=True), default=_now)


def init_db():
    Base.metadata.create_all(engine)
    with SessionLocal.begin() as s:
        if s.scalar(select(func.count()).select_from(Order)) == 0:
            data = json.loads((Path(__file__).parent / "data" / "orders.json").read_text())
            for oid, o in data.items():
                s.add(Order(order_id=oid, customer=o["customer"], items=o["items"], status=o["status"],
                            total=o["total"], tracking=o.get("tracking"), eta=o.get("eta"),
                            delivered_days_ago=o.get("delivered_days_ago")))


def reset_db():
    Base.metadata.drop_all(engine)
    init_db()


def _pk(public_id, prefix):
    try:
        p, n = public_id.strip().upper().split("-")
        return int(n) if p == prefix else None
    except ValueError:
        return None


def get_order(order_id):
    with SessionLocal() as s:
        o = s.get(Order, order_id.strip().upper())
        if not o:
            return None
        return {c.name: getattr(o, c.name) for c in Order.__table__.columns}


def add_ticket(issue, order_id=None):
    with SessionLocal.begin() as s:
        t = Ticket(issue=issue, order_id=order_id)
        s.add(t)
        s.flush()
        return t.as_dict()


def add_refund(order_id, amount, reason):
    with SessionLocal.begin() as s:
        r = Refund(order_id=order_id, amount=amount, reason=reason)
        s.add(r)
        s.flush()
        return r.as_dict()


def add_escalation(summary, reason):
    with SessionLocal.begin() as s:
        e = Escalation(summary=summary, reason=reason)
        s.add(e)
        s.flush()
        return e.as_dict()


def _list(model):
    with SessionLocal() as s:
        return [r.as_dict() for r in s.scalars(select(model).order_by(model.pk.desc()))]


def list_tickets():
    return _list(Ticket)


def list_refunds():
    return _list(Refund)


def list_escalations():
    return _list(Escalation)


def decide_refund(refund_id, approve: bool):
    pk = _pk(refund_id, "RFD")
    if pk is None:
        return None
    with SessionLocal.begin() as s:
        r = s.get(Refund, pk)
        if not r or r.status != "pending_approval":
            return None
        r.status = "approved" if approve else "rejected"
        if approve:
            o = s.get(Order, r.order_id)
            if o:
                o.status = "refunded"
        return r.as_dict()


def resolve_escalation(esc_id):
    pk = _pk(esc_id, "ESC")
    if pk is None:
        return None
    with SessionLocal.begin() as s:
        e = s.get(Escalation, pk)
        if not e:
            return None
        e.status = "resolved"
        return e.as_dict()


def log_chat(message, reply, tool_calls, escalated, latency_ms):
    with SessionLocal.begin() as s:
        s.add(ChatLog(message=message, reply=reply, tool_calls=tool_calls,
                      escalated=escalated, latency_ms=latency_ms))


def metrics():
    with SessionLocal() as s:
        total = s.scalar(select(func.count()).select_from(ChatLog)) or 0
        esc = s.scalar(select(func.count()).select_from(ChatLog).where(ChatLog.escalated.is_(True))) or 0
        avg = s.scalar(select(func.avg(ChatLog.latency_ms)))
        pending = s.scalar(select(func.count()).select_from(Refund).where(Refund.status == "pending_approval")) or 0
        tools = Counter()
        for calls in s.scalars(select(ChatLog.tool_calls).order_by(ChatLog.pk.desc()).limit(1000)):
            tools.update(calls or [])
    return {"chats": total, "escalation_rate": round(esc / total, 3) if total else 0.0,
            "avg_latency_ms": round(avg) if avg else 0, "pending_refunds": pending,
            "tool_usage": dict(tools)}
