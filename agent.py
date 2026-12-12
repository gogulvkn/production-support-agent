"""Agent loop: triage guardrail -> LLM tool-calling loop -> escalation."""
import json
import os
import re

import groq
from groq import Groq

import tools

MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
MAX_STEPS = 6
HANDOFF_REPLY = ("I'm connecting you with a human colleague who will pick this up shortly. "
                 "I've passed along a summary so you won't need to repeat yourself.")

SYSTEM = """You are a customer support agent for ShopEasy.
- For any policy, shipping, warranty, account or product question, call search_kb and answer ONLY from the results.
- App, website or product problems (crashes, errors, not working, defects) with no KB answer: call create_ticket.
  Do not escalate these unless the customer is angry or the issue involves safety, fraud or legal matters.
- If search_kb returns confident=false for anything else (policy gaps, unclear requests), call escalate_to_human.
  Never guess.
- If the customer mentions an order, call check_order_status. If they need one and gave no ID, ask for it.
- Refunds: call check_order_status first. Call process_refund ONLY if status is "delivered" and delivered_days_ago <= 30.
  Otherwise explain why it isn't eligible. If the refund is queued, tell the customer it is pending review by our team.
  Never say it is done. Do not promise follow-up notifications.
- If the customer says the item arrived but the order status is not "delivered", call create_ticket
  (a tracking mismatch) instead of only declining.
- Cancellations: call check_order_status first, then search_kb. Cancellation is only possible while status is
  "processing". If shipped or delivered, explain the return process instead of opening a ticket.
- Report only facts present in tool results. For shipped orders, give the status, tracking number and eta exactly as
  returned. Never invent dates, carriers or locations.
- If the customer already mentioned an order ID earlier in the conversation, reuse it instead of asking again.
- Do not offer features you don't have (attachments, callbacks, phone calls, notifications).
  After create_ticket, reply only with the ticket ID and say the team will review it. Never ask for or suggest
  photos, attachments, screenshots or extra files.
- Keep replies short, friendly and specific."""

TRIAGE = """Classify the customer's latest message. Reply with JSON only:
{"angry": bool, "sensitive": bool, "wants_human": bool}
angry: very frustrated, abusive, or threatening to leave.
sensitive: legal threats, fraud, chargebacks, safety or injury, privacy, hacked account.
wants_human: explicitly asks for a person, agent or manager."""

_SENSITIVE = re.compile(r"sue|lawyer|legal|fraud|chargeback|hacked|stolen|injur|unsafe", re.I)
_HUMAN = re.compile(r"(speak|talk|connect).{0,15}(human|person|manager|agent)|real person", re.I)
_client = None


def client():
    global _client
    if _client is None:
        _client = Groq()  # needs GROQ_API_KEY
    return _client


def _chat(**kw):
    return client().chat.completions.create(model=MODEL, temperature=0, **kw)


def triage(text):
    try:
        r = _chat(response_format={"type": "json_object"},
                  messages=[{"role": "system", "content": TRIAGE}, {"role": "user", "content": text}])
        d = json.loads(r.choices[0].message.content)
        return {k: bool(d.get(k)) for k in ("angry", "sensitive", "wants_human")}
    except Exception:
        return {"angry": False, "sensitive": bool(_SENSITIVE.search(text)),
                "wants_human": bool(_HUMAN.search(text))}


def summarize(messages):
    convo = "\n".join(f"{m['role']}: {m['content']}" for m in messages
                      if m["role"] in ("user", "assistant") and m.get("content"))
    r = _chat(messages=[
        {"role": "system", "content": "Summarise this support conversation for a human agent in 3 short lines: "
                                      "issue, what was tried, what the customer needs."},
        {"role": "user", "content": convo}])
    return r.choices[0].message.content

BUSY_REPLY = "We're very busy right now. Please try again in a few minutes."

def _run(user_msg, history=None):
    try:
        return _run(user_msg, history)
    except groq.RateLimitError:
        return {"reply": BUSY_REPLY, "tool_calls": [], "escalated": False}
    
    """history: list of {'role','content'} (strings). Returns reply + trace."""
    trace = {"tool_calls": [], "escalated": False}
    messages = [{"role": "system", "content": SYSTEM}] + (history or []) + [{"role": "user", "content": user_msg}]

    t = triage(user_msg)
    if any(t.values()):
        reason = next(k for k, v in t.items() if v)
        tools.escalate_to_human(summarize(messages), reason)
        trace.update(escalated=True, tool_calls=["escalate_to_human"])
        return {"reply": HANDOFF_REPLY, **trace}

    for _ in range(MAX_STEPS):
        try:
            resp = _chat(messages=messages, tools=tools.SCHEMAS)
        except groq.BadRequestError:  # malformed tool call: retry once, then hand off
            try:
                resp = _chat(messages=messages, tools=tools.SCHEMAS)
            except groq.BadRequestError:
                tools.escalate_to_human(summarize(messages), "tool_call_error")
                trace["escalated"] = True
                return {"reply": HANDOFF_REPLY, **trace}
        msg = resp.choices[0].message
        if not msg.tool_calls:
            return {"reply": msg.content, **trace}
        messages.append({"role": "assistant", "content": msg.content or "", "tool_calls": [
            {"id": c.id, "type": "function",
             "function": {"name": c.function.name, "arguments": c.function.arguments}} for c in msg.tool_calls]})
        for c in msg.tool_calls:
            name = c.function.name
            trace["tool_calls"].append(name)
            try:
                result = tools.FUNCS[name](**json.loads(c.function.arguments or "{}"))
            except Exception as e:  # bad args / unknown tool: let the model recover
                result = {"error": str(e)}
            messages.append({"role": "tool", "tool_call_id": c.id, "content": json.dumps(result)})
            if name == "escalate_to_human":
                trace["escalated"] = True
        if trace["escalated"]:
            return {"reply": HANDOFF_REPLY, **trace}

    tools.escalate_to_human(summarize(messages), "agent_loop_limit")
    trace["escalated"] = True
    return {"reply": HANDOFF_REPLY, **trace}
