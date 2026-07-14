"""
GroundSet — in miniature.

A working proof of BPOptima's actual architecture:
    AI READS the messy evidence  →  DETERMINISTIC RULES decide  →  AUDIT trail is written.

The point is not "rules instead of AI". It is the division of labour BPOptima sells:
the model does what it is good at (reading a messy document), the client's own rules make
the final call so the outcome cannot be invented, and if the model is not confident it read
the evidence correctly, the system refuses to auto-decide and escalates to a human.

Built for the BPOptima FDE take-home by Sampada Waghode.

Run:  streamlit run app.py
Optional: set ANTHROPIC_API_KEY to use the real Claude API for extraction.
          Without it, a transparent offline parser stands in so the demo always runs.
"""

import os
import re
import json
import random
import hashlib
import datetime as dt

import streamlit as st

# --------------------------------------------------------------------------------------
# Page + styling  (deliberately minimal — this is an instrument, not a site redesign)
# --------------------------------------------------------------------------------------
st.set_page_config(page_title="GroundSet — decision proof", page_icon="⚖️", layout="wide")
st.markdown(
    """
    <style>
      .stApp { background:#0b0e14; }
      h1,h2,h3,h4,p,label,span,div { color:#e6e9ef; }
      .rule-pass { color:#5cd6a0; font-weight:600; }
      .rule-fail { color:#ff6b6b; font-weight:600; }
      .mono { font-family: ui-monospace, Menlo, monospace; }
      .card { background:#131824; border:1px solid #232b3b; border-radius:12px;
              padding:16px 18px; margin-bottom:10px; }
      .decision-APPROVE  { color:#5cd6a0; }
      .decision-REJECT   { color:#ff6b6b; }
      .decision-ESCALATE { color:#f5c451; }
      .hash { font-family: ui-monospace, monospace; font-size:12px; color:#8a93a6;
              word-break:break-all; }
      .pill { display:inline-block; padding:2px 10px; border-radius:999px;
              font-size:12px; border:1px solid #2c3547; color:#9aa4b8; }
      .conf-hi { color:#5cd6a0; } .conf-lo { color:#f5c451; }
    </style>
    """,
    unsafe_allow_html=True,
)

EXTRACTION_TRUST_FLOOR = 0.75   # below this, the system will NOT auto-decide.
POLICY_VERSION = "credit-policy-v1.4"
MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5")

# ======================================================================================
# STAGE 1 — UNDERSTAND.  AI reads a messy document into structured fields + confidence.
# ======================================================================================
FIELDS = ["credit_score", "dti", "income_verified", "employment_years",
          "loan_to_value", "fraud_flag"]


def extract_with_claude(document: str) -> dict | None:
    """Use the real Claude API if a key is present. Returns None on any failure."""
    try:
        import anthropic
    except ImportError:
        return None
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    try:
        client = anthropic.Anthropic()
        schema = ("Return ONLY JSON: {\"fields\":{\"credit_score\":{\"value\":int,\"confidence\":0-1},"
                  "\"dti\":{...},\"income_verified\":{\"value\":bool,...},"
                  "\"employment_years\":{\"value\":int,...},\"loan_to_value\":{\"value\":float,...},"
                  "\"fraud_flag\":{\"value\":bool,...}}}. confidence reflects how clearly the "
                  "document states the value; use low confidence for vague language.")
        msg = client.messages.create(
            model=MODEL, max_tokens=600,
            messages=[{"role": "user",
                       "content": f"Extract loan underwriting fields.\n\n{schema}\n\nDOCUMENT:\n{document}"}],
        )
        text = msg.content[0].text
        text = text[text.index("{"): text.rindex("}") + 1]
        return json.loads(text)["fields"]
    except Exception:
        return None


def extract_offline(document: str) -> dict:
    """
    Transparent stand-in for the model. Regex-based, and — importantly — it reports LOW
    confidence when the document is vague, which is what drives the escalation guardrail.
    """
    d = document.lower()

    def num(pattern, cast=float, default=None):
        m = re.search(pattern, d)
        if not m:
            return default, 0.30                      # not found -> low confidence
        try:
            return cast(m.group(1)), 0.95             # clean numeric hit -> high confidence
        except ValueError:
            return default, 0.30

    vague = any(w in d for w in ["ish", "maybe", "pretty good", "a while", "tbd", "unclear", "approx"])

    cs, cs_c = num(r"(?:credit|fico|bureau)[^0-9]{0,20}(\d{3})", int)
    if "ish" in d or "maybe" in d:                    # e.g. "700ish", "maybe 700"
        m = re.search(r"(\d{3})\s*ish|maybe\s*(\d{3})", d)
        if m:
            cs, cs_c = int(next(g for g in m.groups() if g)), 0.40

    dti, dti_c = num(r"(?:dti|debt[- ]to[- ]income)[^0-9]{0,20}(0?\.\d+)", float)
    ltv, ltv_c = num(r"(?:ltv|loan[- ]to[- ]value)[^0-9]{0,20}(0?\.\d+)", float)
    emp, emp_c = num(r"(\d+)\s*years?", int)

    if any(w in d for w in ["could not verify", "not provided", "unverified", "not confirmed"]):
        inc, inc_c = False, 0.9
    elif any(w in d for w in ["income confirmed", "income verified", "verified"]):
        inc, inc_c = True, 0.9
    else:
        inc, inc_c = False, 0.35

    if "fraud alert" in d or "fraud flag" in d or ("fraud" in d and "no fraud" not in d):
        fraud, fraud_c = True, 0.92
    elif "no fraud" in d:
        fraud, fraud_c = False, 0.92
    else:
        fraud, fraud_c = False, 0.5

    penalty = 0.5 if vague else 1.0                   # vague notes drag confidence down
    return {
        "credit_score":     {"value": cs if cs is not None else 0,   "confidence": round(cs_c * penalty, 2)},
        "dti":              {"value": dti if dti is not None else 1.0, "confidence": round(dti_c * penalty, 2)},
        "income_verified":  {"value": inc,   "confidence": round(inc_c * penalty, 2)},
        "employment_years": {"value": emp if emp is not None else 0,  "confidence": round(emp_c * penalty, 2)},
        "loan_to_value":    {"value": ltv if ltv is not None else 1.0, "confidence": round(ltv_c * penalty, 2)},
        "fraud_flag":       {"value": fraud, "confidence": round(fraud_c * penalty, 2)},
    }


def read_evidence(document: str) -> tuple[dict, dict, float, str]:
    """Returns (applicant_fields, per_field_confidence, overall_confidence, engine_used)."""
    fields = extract_with_claude(document)
    engine = "Claude API (" + MODEL + ")"
    if fields is None:
        fields = extract_offline(document)
        engine = "offline parser (no API key)"
    applicant = {f: fields[f]["value"] for f in FIELDS}
    confs = {f: float(fields[f]["confidence"]) for f in FIELDS}
    overall = round(sum(confs.values()) / len(confs), 2)
    return applicant, confs, overall, engine


# ======================================================================================
# STAGE 2 — DECIDE.  Deterministic rules. Same input -> same output. No randomness. Ever.
# ======================================================================================
RULES = [
    ("R1", "Credit score ≥ 680",            lambda a: a["credit_score"] >= 680,    True),
    ("R2", "Debt-to-income ≤ 0.43",         lambda a: a["dti"] <= 0.43,            True),
    ("R3", "Income independently verified", lambda a: a["income_verified"] is True, True),
    ("R4", "Employment ≥ 2 years",          lambda a: a["employment_years"] >= 2,  False),
    ("R5", "Loan-to-value ≤ 0.80",          lambda a: a["loan_to_value"] <= 0.80,  False),
    ("R6", "No fraud flag on file",         lambda a: a["fraud_flag"] is False,    True),
]


def run_engine(applicant: dict, extraction_confidence: float) -> dict:
    results = [{"id": r[0], "label": r[1], "passed": bool(r[2](applicant)), "critical": r[3]}
               for r in RULES]

    critical_fail    = any((not r["passed"]) and r["critical"] for r in results)
    noncritical_fail = any((not r["passed"]) and not r["critical"] for r in results)

    # GUARDRAIL: if the model isn't sure it read the evidence, do NOT auto-decide.
    if extraction_confidence < EXTRACTION_TRUST_FLOOR:
        decision, reason = "ESCALATE", f"extraction confidence {extraction_confidence} below trust floor {EXTRACTION_TRUST_FLOOR}"
    elif critical_fail:
        decision, reason = "REJECT", "a critical policy rule failed"
    elif noncritical_fail:
        decision, reason = "ESCALATE", "a non-critical rule failed — human confirmation required"
    else:
        decision, reason = "APPROVE", "all policy rules satisfied"

    route = {"APPROVE": "auto-book → funding queue",
             "REJECT": "adverse-action notice → applicant",
             "ESCALATE": "senior underwriter (human review)"}[decision]

    record = {
        "policy_version": POLICY_VERSION, "inputs": applicant,
        "extraction_confidence": extraction_confidence, "rules": results,
        "decision": decision, "reason": reason,
        "confidence": round(sum(r["passed"] for r in results) / len(results), 3),
        "route": route,
    }
    record["audit_hash"] = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()
    return record


def raw_llm_decision(applicant: dict) -> dict:
    """A general LLM with NO rule harness — deliberately non-deterministic, to show drift."""
    return {
        "verdict": random.choice(["Approve", "Likely approve", "Decline",
                                  "Refer to underwriter", "Approve with conditions"]),
        "confidence": round(random.uniform(0.55, 0.95), 2),
        "rationale": random.choice(["looks creditworthy overall", "debt is high but income offsets",
                                    "borderline, leaning cautious", "broadly acceptable",
                                    "some concerns, nothing disqualifying"]),
    }


# ======================================================================================
# Evidence documents  (messy, natural-language — this is what GroundSet would ingest)
# ======================================================================================
DOCUMENTS = {
    "Clean approval": (
        "Applicant: A. Sharma. Credit bureau report shows a FICO score of 744. Two years of "
        "W-2s and recent pay stubs received; income verified. Debt-to-income about 0.31. "
        "Employed at the same firm for 6 years. Requested loan is loan-to-value 0.72. No fraud on file."
    ),
    "Borderline → escalate": (
        "Applicant M. Okoye. Credit score reported 702. Income documents received and verified. "
        "DTI 0.39. Started current job 1 years ago. Loan-to-value 0.83. No fraud indicators."
    ),
    "Hard reject": (
        "Applicant R. Costa. Credit score 612. Could not verify income — pay stubs not provided. "
        "Debt-to-income 0.51. Employed 3 years. LTV 0.79. No fraud flag."
    ),
    "Fraud flag": (
        "Applicant identity uncertain. Bureau score 760, but the SSN triggered a fraud alert on file. "
        "DTI 0.22, income verified, employed 8 years, loan-to-value 0.60."
    ),
    "Vague note → can't trust the read": (
        "Branch note: applicant walked in, said credit is pretty good maybe 700ish, didn't bring docs, "
        "income not confirmed yet, debt unclear, been working a while. LTV tbd. follow up."
    ),
}

if "audit_log" not in st.session_state:
    st.session_state.audit_log = []

# --------------------------------------------------------------------------------------
# Header
# --------------------------------------------------------------------------------------
st.markdown("## ⚖️ GroundSet, in miniature")
st.markdown(
    "<span class='pill'>Understand → Decide → Route → Audit</span> &nbsp; "
    "The model **reads** the messy evidence. The client's **deterministic rules** make the "
    "call, so the outcome can't be invented. If the model isn't sure it read the evidence, "
    "the system **won't auto-decide** — it escalates to a human.",
    unsafe_allow_html=True,
)
st.divider()

# --------------------------------------------------------------------------------------
# Sidebar — the raw evidence
# --------------------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### The evidence (a document)")
    case = st.selectbox("Case file", list(DOCUMENTS.keys()))
    document = st.text_area("Raw underwriting note", DOCUMENTS[case], height=200)
    st.caption("This is the messy input GroundSet ingests. Edit it and watch the pipeline re-run.")

applicant, confs, overall_conf, engine_used = read_evidence(document)
record = run_engine(applicant, overall_conf)

# --------------------------------------------------------------------------------------
# STAGE 1 — the AI read
# --------------------------------------------------------------------------------------
st.markdown("### 1 · Understand — the model reads the document")
st.markdown(f"<span class='pill'>extractor: {engine_used}</span>", unsafe_allow_html=True)
cols = st.columns(3)
for i, f in enumerate(FIELDS):
    c = confs[f]
    cls = "conf-hi" if c >= EXTRACTION_TRUST_FLOOR else "conf-lo"
    cols[i % 3].markdown(
        f"<div class='card'><div style='font-size:12px;color:#8a93a6'>{f}</div>"
        f"<div style='font-size:20px;font-weight:700'>{applicant[f]}</div>"
        f"<div class='{cls}' style='font-size:12px'>read confidence {c}</div></div>",
        unsafe_allow_html=True,
    )
oc_cls = "conf-hi" if overall_conf >= EXTRACTION_TRUST_FLOOR else "conf-lo"
st.markdown(
    f"Overall extraction confidence: <b class='{oc_cls}'>{overall_conf}</b> "
    f"(trust floor {EXTRACTION_TRUST_FLOOR}). "
    + ("Below the floor → the system will refuse to auto-decide." if overall_conf < EXTRACTION_TRUST_FLOOR
       else "Above the floor → safe to let the rules decide."),
    unsafe_allow_html=True,
)
st.divider()

# --------------------------------------------------------------------------------------
# STAGE 2 — rules + decision
# --------------------------------------------------------------------------------------
left, right = st.columns([1.15, 1])
with left:
    st.markdown("### 2 · Decide — the client's rules fire, visibly")
    st.caption(f"Policy `{POLICY_VERSION}` — owned and versioned by the client.")
    for r in record["rules"]:
        mark = "<span class='rule-pass'>PASS</span>" if r["passed"] else "<span class='rule-fail'>FAIL</span>"
        crit = " · <span class='pill'>critical</span>" if r["critical"] else ""
        st.markdown(f"<div class='card'><span class='mono'>{r['id']}</span> &nbsp; {r['label']}{crit} "
                    f"&nbsp;→&nbsp; {mark}</div>", unsafe_allow_html=True)

with right:
    st.markdown("### 3 · Route")
    d = record["decision"]
    st.markdown(
        f"<div class='card'><div style='font-size:34px;font-weight:800' class='decision-{d}'>{d}</div>"
        f"<div style='color:#8a93a6'>{record['reason']}</div>"
        f"<div style='margin-top:8px'>Rules confidence <b>{record['confidence']}</b></div>"
        f"<div style='margin-top:6px'>Route → <b>{record['route']}</b></div></div>",
        unsafe_allow_html=True,
    )
    st.markdown("### 4 · Audit record")
    st.markdown(
        f"<div class='card'><span class='pill'>immutable</span> written at decision time"
        f"<div class='hash' style='margin-top:8px'>sha256: {record['audit_hash']}</div></div>",
        unsafe_allow_html=True,
    )
    if st.button("Commit to audit log", type="primary"):
        st.session_state.audit_log.insert(0, {
            "ts": dt.datetime.now().isoformat(timespec="seconds"),
            "case": case, "decision": record["decision"],
            "extract_conf": overall_conf, "hash": record["audit_hash"][:16] + "…",
        })

st.divider()

# --------------------------------------------------------------------------------------
# THE PROOF — determinism vs. a raw LLM
# --------------------------------------------------------------------------------------
st.markdown("### 5 · The proof — same evidence, run twice")
st.caption("The risk officer isn't asked to trust the AI's judgment. They trust their own "
           "rules — and the rules don't drift.")
c1, c2 = st.columns(2)
with c1:
    st.markdown("#### GroundSet (AI read + rules)")
    if st.button("Run twice ▸", key="det"):
        r1, r2 = run_engine(applicant, overall_conf), run_engine(applicant, overall_conf)
        for i, r in enumerate((r1, r2), 1):
            st.markdown(f"<div class='card'>Run {i} → <b class='decision-{r['decision']}'>{r['decision']}</b>"
                        f"<div class='hash'>{r['audit_hash']}</div></div>", unsafe_allow_html=True)
        if r1["audit_hash"] == r2["audit_hash"]:
            st.success("✅ Identical decision, identical hash. Byte-for-byte reproducible.")
with c2:
    st.markdown("#### A general LLM (no rule harness)")
    if st.button("Run twice ▸", key="llm"):
        l1, l2 = raw_llm_decision(applicant), raw_llm_decision(applicant)
        for i, l in enumerate((l1, l2), 1):
            st.markdown(f"<div class='card'>Run {i} → <b>{l['verdict']}</b> · conf {l['confidence']}"
                        f"<br><span style='color:#8a93a6'>{l['rationale']}</span></div>",
                        unsafe_allow_html=True)
        if (l1["verdict"], l1["confidence"]) != (l2["verdict"], l2["confidence"]):
            st.error("⚠️ Same evidence, different answer. No hash. Nothing a regulator can replay.")

st.divider()

# --------------------------------------------------------------------------------------
# The audit trail
# --------------------------------------------------------------------------------------
st.markdown("### 6 · Audit trail — what a regulator sees")
if st.session_state.audit_log:
    st.dataframe(st.session_state.audit_log, use_container_width=True, hide_index=True)
else:
    st.caption("Commit a decision above to write the first audit entry.")
