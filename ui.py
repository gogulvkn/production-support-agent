"""Gradio front end. Talks to the FastAPI service over HTTP."""
import os

import gradio as gr
import requests

API = os.getenv("API_URL", "http://127.0.0.1:8000")
HEADERS = {"X-API-Key": os.getenv("ADMIN_API_KEY", "")}


def _text(content):
    if isinstance(content, list):
        return " ".join(p.get("text", "") for p in content if isinstance(p, dict))
    return content or ""


def chat(message, history):
    hist = [{"role": m["role"], "content": _text(m["content"])} for m in history]
    try:
        r = requests.post(f"{API}/chat", json={"message": message, "history": hist}, timeout=180)
        r.raise_for_status()
        return r.json()["reply"]
    except requests.HTTPError as e:
        return f"Service error {e.response.status_code}: {e.response.text[:200]}"
    except requests.RequestException as e:
        return f"Sorry, the support service is unavailable ({e.__class__.__name__})."


def _get(path):
    try:
        r = requests.get(f"{API}{path}", headers=HEADERS, timeout=15)
        r.raise_for_status()
        return r.json()
    except requests.RequestException:
        return []


def queue():
    rf = [[r["id"], r["order_id"], r["amount"], r["reason"], r["status"]] for r in _get("/refunds")]
    es = [[e["id"], e["reason"], e["summary"], e["status"]] for e in _get("/escalations")]
    tk = [[t["id"], t["order_id"], t["issue"], t["status"]] for t in _get("/tickets")]
    m = _get("/metrics")
    return rf, es, tk, (m if isinstance(m, dict) else {})


def act(path):
    try:
        r = requests.post(f"{API}{path}", headers=HEADERS, timeout=15)
        return "Done" if r.ok else r.json().get("detail", "Failed")
    except requests.RequestException as e:
        return f"Error: {e.__class__.__name__}"


with gr.Blocks(title="Production AI Support Agent") as demo:
    with gr.Tab("Customer chat"):
        gr.ChatInterface(chat, examples=["Where is my order ORD-1002?", "What's your return policy?",
                                         "I want a refund for ORD-1003, it arrived damaged",
                                         "Let me speak to a human"])
    with gr.Tab("Human agent queue"):
        rf = gr.Dataframe(headers=["id", "order", "amount", "reason", "status"], interactive=False,
                          wrap=True, column_widths=["14%", "14%", "12%", "40%", "20%"])
        with gr.Row():
            rid = gr.Textbox(label="Refund ID", placeholder="RFD-0001")
            ok = gr.Button("Approve", variant="primary")
            no = gr.Button("Reject")
        msg = gr.Textbox(label="Result", interactive=False)
        es = gr.Dataframe(headers=["id", "reason", "summary", "status"], interactive=False,
                          wrap=True, column_widths=["14%", "14%", "58%", "14%"])
        with gr.Row():
            eid = gr.Textbox(label="Escalation ID", placeholder="ESC-0001")
            res = gr.Button("Mark resolved")
        tk = gr.Dataframe(headers=["id", "order", "issue", "status"], interactive=False,
                          wrap=True, column_widths=["14%", "14%", "58%", "14%"])
        stats = gr.JSON(label="Metrics")
        refresh = gr.Button("Refresh")
        ok.click(lambda i: act(f"/refunds/{i.strip().upper()}/approve"), rid, msg)
        no.click(lambda i: act(f"/refunds/{i.strip().upper()}/reject"), rid, msg)
        res.click(lambda i: act(f"/escalations/{i.strip().upper()}/resolve"), eid, msg)
        refresh.click(queue, None, [rf, es, tk, stats])
        gr.Timer(5).tick(queue, None, [rf, es, tk, stats])

if __name__ == "__main__":
    demo.launch(server_name="0.0.0.0", server_port=int(os.getenv("PORT", "7860")))
