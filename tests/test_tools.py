import store
import tools


def test_refund_delivered_within_window_is_queued():
    r = tools.process_refund("ORD-1003", "damaged")
    assert r["status"] == "pending_approval" and r["amount"] == 24.5
    assert store.list_refunds()[0]["status"] == "pending_approval"


def test_refund_outside_window_rejected():
    assert tools.process_refund("ORD-1004", "changed mind")["status"] == "rejected"


def test_refund_not_delivered_rejected():
    assert tools.process_refund("ORD-1002", "x")["status"] == "rejected"
    assert tools.process_refund("ORD-1005", "x")["status"] == "rejected"


def test_refund_unknown_order_rejected():
    assert tools.process_refund("ORD-9999", "x")["status"] == "rejected"


def test_approve_marks_order_refunded():
    rid = tools.process_refund("ORD-1003", "damaged")["refund_id"]
    assert store.decide_refund(rid, True)["status"] == "approved"
    assert store.get_order("ORD-1003")["status"] == "refunded"
    assert store.decide_refund(rid, True) is None  # cannot decide twice


def test_order_lookup_case_insensitive_and_missing():
    assert tools.check_order_status("ord-1002")["tracking"] == "TRK-88231"
    assert "error" in tools.check_order_status("ORD-0000")


def test_ticket_and_escalation_persist():
    t = tools.create_ticket("app crashes", None)
    e = tools.escalate_to_human("summary", "angry")
    assert t["id"].startswith("TCK-") and e["status"] == "escalated"
    assert len(store.list_tickets()) == 1 and len(store.list_escalations()) == 1
