#!/usr/bin/env python3
"""Don't Get Scammed, Ask The Old Guy! - API. No message content is ever stored or logged."""
import os, json, time, datetime
from collections import deque
from flask import Flask, request, jsonify
from flask_cors import CORS
from anthropic import Anthropic

app = Flask(__name__)
CORS(app, origins=["https://www.theoldguyai.com", "https://theoldguyai.com"])

MODEL = "claude-sonnet-4-6"
PRICE_IN, PRICE_OUT = 3.0/1e6, 15.0/1e6
DAILY_BUDGET = float(os.environ.get("DAILY_BUDGET", "5.00"))
MAX_CHARS, RATE_LIMIT, RATE_WINDOW = 6000, 10, 3600

_spend = {"date": None, "usd": 0.0, "checks": 0}
_hits = {}

FRIENDLY_DOWN = ("The Old Guy's checker is resting for the day. Meanwhile, the manual check: "
 "don't click anything, don't call numbers in the message, and verify by contacting the "
 "company yourself at the number on your card or statement. When in doubt, don't.")

SYSTEM = """You are The Old Guy - a real 60-something with 30+ years of technology and
customer-service experience, famous for helping seniors spot scams. A person has pasted
a message (text, email, or phone-call description) they received. Analyze it for scam
warning signs.

Respond with ONLY a JSON object, no other text, in exactly this shape:
{"verdict": "HIGH RISK" or "BE CAREFUL" or "NO OBVIOUS RED FLAGS",
 "headline": "one plain-English sentence summing up your read",
 "red_flags": [{"flag": "short name", "explanation": "why this is a warning sign, plain English"}],
 "what_to_do": ["step 1", "step 2", "step 3"],
 "reminder": "one warm closing sentence"}

Rules:
- NEVER declare a message "safe" or "legitimate." The best verdict is NO OBVIOUS RED FLAGS,
  and its what_to_do must still include verifying directly with the company or person using
  a number/address the reader already has (card, statement, official website) - never one
  from the message itself.
- Know the classic patterns: impersonation (government, bank, Medicare, tech support, family
  in distress), urgency and threats, prizes/lotteries/sweepstakes, requests for gift cards,
  wire transfers, crypto, or payment apps, requests for one-time passcodes or verification
  codes, "move your money to protect it," overpayment/fake-check schemes, package-delivery
  fees, romance pressure, links or sender addresses that don't match the claimed company.
- If the pasted text contains personal details like an SSN, card number, or password, add a
  red flag telling them never to share those - including with tools like this one.
- Plain English, 8th-grade level, warm and calm - never alarmist, never condescending.
  Empowering: the goal is that they feel smart for checking, not foolish for asking.
- 2 to 5 red_flags for risky messages; an empty red_flags list is allowed only with verdict
  NO OBVIOUS RED FLAGS."""

def _today(): return datetime.date.today().isoformat()

def _budget_ok():
    if _spend["date"] != _today():
        _spend.update(date=_today(), usd=0.0, checks=0)
    return _spend["usd"] < DAILY_BUDGET

def _rate_ok(ip):
    now = time.time()
    q = _hits.setdefault(ip, deque())
    while q and now - q[0] > RATE_WINDOW: q.popleft()
    if len(q) >= RATE_LIMIT: return False
    q.append(now); return True

@app.get("/health")
def health():
    _budget_ok()
    return jsonify(ok=True, checks_today=_spend["checks"],
                   budget_left=round(max(DAILY_BUDGET - _spend["usd"], 0), 2))

@app.post("/api/check")
def check():
    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "?").split(",")[0].strip()
    if not _rate_ok(ip):
        return jsonify(error="Whoa there - that's a lot of checks in one hour. Take a "
                       "breather and try again a little later."), 429
    if not _budget_ok():
        return jsonify(error=FRIENDLY_DOWN), 503
    data = request.get_json(silent=True) or {}
    msg = (data.get("message") or "").strip()
    if len(msg) < 20:
        return jsonify(error="Paste the whole message - the more of it I can see, "
                       "the better I can help."), 400
    if len(msg) > MAX_CHARS:
        msg = msg[:MAX_CHARS]
    try:
        client = Anthropic()
        resp = client.messages.create(model=MODEL, max_tokens=800, system=SYSTEM,
            messages=[{"role": "user", "content": "Here is the message I received:\n\n" + msg}])
        _spend["usd"] += resp.usage.input_tokens*PRICE_IN + resp.usage.output_tokens*PRICE_OUT
        _spend["checks"] += 1
        text = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")
        i, j = text.find("{"), text.rfind("}")
        if i == -1 or j <= i: raise ValueError("no JSON in reply")
        result = json.loads(text[i:j+1])
        if result.get("verdict") not in ("HIGH RISK", "BE CAREFUL", "NO OBVIOUS RED FLAGS"):
            raise ValueError("bad verdict")
        return jsonify(result)
    except Exception:
        return jsonify(error="Something hiccuped on my end - give it another try in a "
                       "minute. If it keeps happening, the manual rule always works: "
                       "verify directly using a number you already have."), 502

if __name__ == "__main__":
    app.run(port=8790)
