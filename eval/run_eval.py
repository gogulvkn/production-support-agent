"""Run: python eval/run_eval.py   (needs GROQ_API_KEY). Exits 1 if the pass rate falls below MIN_ACCURACY.

Case fields: msg, escalate, and optionally history, expect_tools, forbid_tools, expect_text, forbid_text.
"""
import json
import re
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agent  # noqa: E402
import store  # noqa: E402

MIN_ACCURACY = float(os.getenv("MIN_ACCURACY", "0.9"))

def norm(s):
    return re.sub(r"[\u2010-\u2015\u2212]", "-", s or "").lower()

store.reset_db()
cases = json.loads((Path(__file__).parent / "cases.json").read_text(encoding="utf-8"))
tp = fp = fn = tool_ok = passed = text_total = text_ok = 0
for c in cases:
    out = agent.run(c["msg"], c.get("history"))
    called = set(out["tool_calls"])
    #reply = (out["reply"] or "").lower()
    reply = norm(out["reply"])
    ok_tools = set(c.get("expect_tools", [])) <= called and not (set(c.get("forbid_tools", [])) & called)
    #ok_text = (all(t.lower() in reply for t in c.get("expect_text", []))
               #and not any(t.lower() in reply for t in c.get("forbid_text", [])))
    ok_text = (all(norm(t) in reply for t in c.get("expect_text", []))
               and not any(norm(t) in reply for t in c.get("forbid_text", [])))
    if "expect_text" in c or "forbid_text" in c:
        text_total += 1
        text_ok += ok_text
    ok_esc = out["escalated"] == c["escalate"]
    tool_ok += ok_tools
    passed += ok_tools and ok_text and ok_esc
    tp += out["escalated"] and c["escalate"]
    fp += out["escalated"] and not c["escalate"]
    fn += (not out["escalated"]) and c["escalate"]
    flag = "PASS" if ok_tools and ok_text and ok_esc else "FAIL"
    why = "" if ok_text else " | reply check failed"
    print(f"{flag} | {c['msg'][:45]:45} | {sorted(called)} | esc={out['escalated']}{why}")
    if not ok_text:
        print(f"      reply: {out['reply']}")
    time.sleep(1)

n = len(cases)
print(f"\nCases passed: {passed}/{n}")
print(f"Tool-call accuracy: {tool_ok}/{n}")
print(f"Reply checks: {text_ok}/{text_total}")
print(f"Escalation precision: {tp / max(tp + fp, 1):.2f}  recall: {tp / max(tp + fn, 1):.2f}")
sys.exit(0 if passed / n >= MIN_ACCURACY else 1)
