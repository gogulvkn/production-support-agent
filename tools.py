"""Agent tools and their JSON schemas."""
import kb
import store


def search_kb(query: str):
    hits = kb.search(query)
    top = hits[0]["score"] if hits else 0
    return {"results": hits, "confident": top >= kb.MIN_SCORE}


def check_order_status(order_id: str):
    o = store.get_order(order_id)
    return o if o else {"error": f"Order {order_id} not found"}


def create_ticket(issue: str, order_id: str = None):
    return store.add_ticket(issue, order_id)


def process_refund(order_id: str, reason: str):
    """Never refunds directly: validates, then queues for human approval."""
    o = store.get_order(order_id)
    if not o:
        return {"status": "rejected", "reason": "Order not found"}
    if o["status"] != "delivered":
        return {"status": "rejected", "reason": f"Order is '{o['status']}', only delivered orders can be refunded"}
    if o["delivered_days_ago"] > 30:
        return {"status": "rejected", "reason": "Outside the 30-day return window"}
    r = store.add_refund(o["order_id"], o["total"], reason)
    return {"status": "pending_approval", "refund_id": r["id"], "amount": r["amount"]}


def escalate_to_human(summary: str, reason: str):
    e = store.add_escalation(summary, reason)
    return {"status": "escalated", "escalation_id": e["id"]}


FUNCS = {f.__name__: f for f in
         (search_kb, check_order_status, create_ticket, process_refund, escalate_to_human)}


def _tool(name, desc, props, required):
    return {"type": "function", "function": {"name": name, "description": desc,
            "parameters": {"type": "object", "properties": props, "required": required}}}


S = {"type": "string"}
S_OPT = {"type": ["string", "null"]}
SCHEMAS = [
    _tool("search_kb", "Search FAQ, policies and product docs. Returns chunks and a 'confident' flag.",
          {"query": S}, ["query"]),
    _tool("check_order_status", "Look up an order by ID (format ORD-1234).", {"order_id": S}, ["order_id"]),
    _tool("create_ticket", "Open a support ticket for an issue the knowledge base cannot resolve.",
          {"issue": S, "order_id": S_OPT}, ["issue"]),
    _tool("process_refund", "Request a refund. It is queued for human approval, not executed instantly.",
          {"order_id": S, "reason": S}, ["order_id", "reason"]),
    _tool("escalate_to_human", "Hand off to a human with a short summary. Use when unsure.",
          {"summary": S, "reason": S}, ["summary", "reason"]),
]
