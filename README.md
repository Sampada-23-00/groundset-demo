# GroundSet, in miniature

A working proof of the one thing bpoptima.com only *claims*: a decision is
**derived from the client's own deterministic rules**, not invented by a model —
and the **same evidence produces the same decision, every time**, with a full audit trail.

Built for the BPOptima FDE take-home by Sampada Waghode.

## Run
Double-click `run.bat`, or:
```
python -m streamlit run app.py
```
Opens at http://localhost:8501

## The thesis (this is NOT "rules instead of AI")
BPOptima's product is a **division of labour**: the model does what it is good at —
reading messy evidence — and the client's **deterministic rules** make the final call so
the outcome can't be invented. This demo shows that split, plus the senior move most
candidates miss: **when the model isn't confident it read the evidence, the system
refuses to auto-decide and escalates to a human.**

## What it shows (maps 1:1 to Understand → Decide → Route → Audit)
1. **Understand** — Claude (or an offline parser) reads a messy underwriting note into
   structured fields, each with a **read confidence**. Below a trust floor → escalate.
2. **Decide** — the client's policy (`credit-policy-v1.4`) fires one rule at a time, visibly.
3. **Route** — approve → funding / reject → adverse-action / escalate → human underwriter.
4. **Audit** — immutable sha256 over the whole decision (inputs + rules + extraction conf).
5. **The proof** — run the same evidence twice: GroundSet returns an *identical hash*;
   a general LLM *drifts*. Wire the real Claude API in `raw_llm_decision()` — it still drifts.
6. **Audit trail** — the log a regulator would replay.

## Why this idea (the defense)
- **Convinces:** the Chief Risk Officer and the CTO. It turns their strongest claim —
  determinism + auditability — into something you *feel* in 10 seconds instead of read,
  and shows AI used *safely* (extraction) rather than dangerously (final judgment).
- **Sacrifices:** breadth. It bets the whole moment on one interaction and doesn't redesign
  the marketing site. Accepted because for a regulated buyer, one moment of *earned* trust
  beats paragraphs of *claimed* trust.
- **Rejected:** an AI chatbot (their own site says enterprises "don't need smarter chat,
  they need controllable systems" — a hallucination-capable bot contradicts the thesis);
  and a flashy 3D redesign (their site is already modern — aesthetics solves a non-problem).

## Note on honesty
The extraction/evidence layer and the rule set are **illustrative**, labeled as such in the
UI. The point isn't that these are BPOptima's real rules — it's that *the client owns them*
and they fire the same way every time. Faking a live engine would destroy exactly the trust
this demo is meant to build.
