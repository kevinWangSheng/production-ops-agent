"""Supplementary stats for the perf-gap analysis (read-only, stdlib).

Prompt variants, K8s-only rounds on non-kubernetes questions, OpsPilot seconds by step
count minus the final and rejected report rounds, and Holmes timings on question 101.

usage: python3 -I scripts/perf_gap_holmes/extra.py <repo-root>
See docs/evidence/perf-gap-holmes-2026-12-06/README.md."""

import collections
import glob
import json
import statistics as st
import sys
from datetime import datetime

R = sys.argv[1]
base = f"{R}/docs/evidence/rental-2026-11-20/full"


def ts(s):
    return datetime.fromisoformat(s).timestamp()


def med(a):
    a = [x for x in a if x is not None]
    return round(st.median(a), 1) if a else None


pv = collections.Counter()
be = collections.Counter()
rows = []
k8s_sec = 0
tot = 0
per_q = {}
K8S = {
    "kubernetes_jq_query",
    "kubernetes_tabular_query",
    "kubernetes_count",
    "fetch_pod_logs",
    "kubernetes_events",
    "kubectl_describe",
}
for f in glob.glob(f"{base}/opspilot/*/*/trial-*/summary.json"):
    j = json.load(open(f))
    exp = j.get("experiment", "")
    if "todo-hard" in exp or "todo-283-off" in exp:
        continue
    run = j["run"]
    he = j["holmes_eval"]
    pv[run["versions"]["prompt_revision"].rsplit("-", 1)[0]] += 1
    backend = (he.get("data_plane") or {}).get("backend")
    be[backend] += 1
    steps = [s for s in run["steps"] if s.get("kind") != "conclusion"]
    aud = run["audit"]["entries"]
    ev = []
    claim = None
    for e in aud:
        d = e.get("detail") or {}
        t = ts(e["recorded_at"])
        if e["category"] == "query":
            ev.append(("tool", t, d))
        elif e["category"] == "input":
            ev.append(("step", t, d))
        elif d.get("kind") == "run_claimed" and claim is None:
            claim = t
    ev.sort(key=lambda x: x[1])
    rs = []
    prev = claim
    for k, t, d in ev:
        if k == "step":
            rs.append(dict(m=t - prev, t=t, tools=[]))
            prev = t
        elif rs:
            rs[-1]["tools"].append(d)
            prev = t
    for r, s in zip(rs, steps):
        r["st"] = s["status"]
    f2c = ts(run["conclusion_step"]["observed_at"]) - ts(steps[0]["observed_at"])
    fin = rs[-1]["m"]
    rej = sum(r["m"] for r in rs[:-1] if r["st"] == "response_committed")
    rows.append((len(rs), f2c, f2c - fin - rej))
    if backend != "kubernetes":
        for r in rs[1:]:
            if r["tools"] and all(t.get("tool") in K8S for t in r["tools"]):
                k8s_sec += r["m"]
    tot += sum(r["m"] for r in rs)
print("prompt variants", dict(pv))
print("backends", dict(be))
print(
    f"K8s/pod-log-only rounds on non-kubernetes-backend questions: {k8s_sec:.0f}s of model time {tot:.0f}s ({100 * k8s_sec / tot:.1f}%)"
)
b = collections.defaultdict(list)
for n, a, c in rows:
    b[min(n, 16)].append((a, c))
print("steps: OpsPilot total | minus final&rejected")
for n in sorted(b):
    print(n, med([x[0] for x in b[n]]), med([x[1] for x in b[n]]), len(b[n]))
H = []
for f in glob.glob(f"{base}/holmes/*/101_*/trial-*/summary.json"):
    h = json.load(open(f))["holmes_compare"]
    H.append((h["trial"], h["seconds"], h["llm_calls"], h["tool_calls"]))
print("101 holmes", sorted(H))
