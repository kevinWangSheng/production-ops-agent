#!/usr/bin/env python3
"""OpsPilot vs HolmesGPT step/latency gap on the Holmes question set (read-only, stdlib).

Reads frozen summary.json under docs/evidence/rental-<day>/full. By default only the
main pool (excludes the todo-hard and todo-283-off experiments); pass --all to keep them.
Extra numeric args after <day> print the per-round trace of one run of that question.

usage: python3 -I scripts/perf_gap_holmes/analyze.py <repo-root> [day=2026-11-20] [qid ...] [--all]
See docs/evidence/perf-gap-holmes-2026-12-06/README.md."""

import collections
import glob
import json
import statistics as st
import sys
from datetime import datetime

R = sys.argv[1]
day = sys.argv[2] if len(sys.argv) > 2 else "2026-11-20"
base = f"{R}/docs/evidence/rental-{day}/full"


def ts(s):
    return datetime.fromisoformat(s).timestamp()


def q(a, p):
    a = sorted(x for x in a if x is not None)
    if not a:
        return None
    i = (len(a) - 1) * p
    lo = int(i)
    hi = min(lo + 1, len(a) - 1)
    return round(a[lo] + (a[hi] - a[lo]) * (i - lo), 1)


def med(a):
    return q(a, 0.5)


MAINONLY = "--all" not in sys.argv
ops = []
for f in sorted(glob.glob(f"{base}/opspilot/*/*/trial-*/summary.json")):
    j = json.load(open(f))
    run = j.get("run") or {}
    he = j.get("holmes_eval", {})
    exp = j.get("experiment", "")
    if MAINONLY and ("todo-hard" in exp or "todo-283-off" in exp):
        continue
    steps = [s for s in run.get("steps") or [] if s.get("kind") != "conclusion"]
    if not steps:
        continue
    aud = (run.get("audit") or {}).get("entries") or []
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
    rounds = []
    prev = claim
    for kind, t, d in ev:
        if kind == "step":
            rounds.append(dict(model=t - prev, t=t, tools=[]))
            prev = t
        elif rounds:
            rounds[-1]["tools"].append(d | {"_t": t})
            prev = t
    assert len(rounds) == len(steps), f
    ooo = 0
    for r, s in zip(rounds, steps):
        r["status"] = s["status"]
        r["tool"] = (max(x["_t"] for x in r["tools"]) - r["t"]) if r["tools"] else 0.0
        idx = [
            int(x["operation_id"].rsplit("-t", 1)[1])
            for x in r["tools"]
            if "-t" in (x.get("operation_id") or "")
        ]
        if idx != sorted(idx):
            ooo += 1
    obs = run.get("observations") or []
    qk = collections.Counter(
        (o.get("tool"), json.dumps(o.get("query"), sort_keys=True)) for o in obs
    )
    cov = (run.get("investigation_evidence") or {}).get("coverage") or [{}]
    rep = run.get("report") if isinstance(run.get("report"), dict) else {}
    tok = run.get("tokens") or {}
    ops.append(
        dict(
            qid=he.get("qid"),
            exp=exp,
            trial=he.get("trial"),
            passed=(he.get("judge") or {}).get("passed"),
            f2c=ts(run["conclusion_step"]["observed_at"]) - ts(steps[0]["observed_at"]),
            rounds=rounds,
            n=len(rounds),
            tools=[
                (t.get("tool"), t.get("result_code"), t.get("reason"))
                for t in run.get("tool_requests") or []
            ],
            ooo=ooo,
            dup_obs=sum(c - 1 for c in qk.values() if c > 1),
            dup_skipped=cov[0].get("duplicates_skipped"),
            claims=len(rep.get("claims") or []),
            rep_bytes=len(json.dumps(rep, ensure_ascii=False)) if rep else 0,
            tokens=tok.get("total_tokens"),
            completion=tok.get("completion_tokens"),
            prompt=tok.get("prompt_tokens"),
        )
    )
hol = []
for f in sorted(glob.glob(f"{base}/holmes/*/*/trial-*/summary.json")):
    h = json.load(open(f)).get("holmes_compare", {})
    hol.append(
        dict(
            qid=h.get("qid"),
            sec=h.get("seconds"),
            llm=h.get("llm_calls"),
            tools=h.get("tool_calls"),
            passed=(h.get("judge") or {}).get("passed"),
        )
    )
print(
    f"## pools  OpsPilot runs={len(ops)} (main only={MAINONLY})  Holmes trials={len(hol)}"
)
print(
    "OpsPilot first->conclusion p50/p95",
    med([o["f2c"] for o in ops]),
    q([o["f2c"] for o in ops], 0.95),
)
hs = [h["sec"] for h in hol]
print(
    "Holmes holmes_duration p50/p95",
    med(hs),
    q(hs, 0.95),
    "n",
    sum(x is not None for x in hs),
)
print(
    "rounds p50 OpsPilot",
    med([o["n"] for o in ops]),
    "Holmes llm_calls p50",
    med([h["llm"] for h in hol]),
)
print(
    "tool calls p50 OpsPilot",
    med([len(o["tools"]) for o in ops]),
    "Holmes",
    med([h["tools"] for h in hol]),
)
print(
    "tokens p50 OpsPilot total/prompt/completion",
    med([o["tokens"] for o in ops]),
    med([o["prompt"] for o in ops]),
    med([o["completion"] for o in ops]),
    " Holmes: not in frozen data",
)
# time split
M = sum(r["model"] for o in ops for r in o["rounds"])
T = sum(r["tool"] for o in ops for r in o["rounds"])
print(
    f"\n## time split (sum over runs): model-side {M:.0f}s, tool wait {T:.0f}s ({100 * T / (M + T):.1f}%) ; per-run tool wait p50 {med([sum(r['tool'] for r in o['rounds']) for o in ops])}s"
)
print(
    "timeout tool wait",
    round(
        sum(
            r["tool"]
            for o in ops
            for r in o["rounds"]
            if any(t.get("reason") == "TOOL_TIMEOUT" for t in r["tools"])
        )
    ),
)
tr = [r for o in ops for r in o["rounds"] if r["tools"]]
print(
    "tools/tool-round mean",
    round(sum(len(r["tools"]) for r in tr) / len(tr), 2),
    "multi-tool rounds",
    sum(len(r["tools"]) > 1 for r in tr),
    "/",
    len(tr),
    "rounds with out-of-order commits",
    sum(o["ooo"] for o in ops),
)
nf = [r["model"] for o in ops for r in o["rounds"][1:-1]]
fin = [o["rounds"][-1]["model"] for o in ops]
print(
    "model latency p50/p90: round1",
    med([o["rounds"][0]["model"] for o in ops]),
    " middle",
    med(nf),
    q(nf, 0.9),
    " final",
    med(fin),
    q(fin, 0.9),
)
# categories
cat = collections.defaultdict(lambda: [0, 0.0])
for o in ops:
    n = o["n"]
    for i, r in enumerate(o["rounds"]):
        s = r["model"] + r["tool"]
        if r["status"] == "response_committed":
            k = "final_report" if i == n - 1 else "rejected_report_first_try"
        elif not r["tools"]:
            k = "tool_round_all_duplicate_or_todo"
        elif i == 0:
            k = "round1"
        elif all(t.get("reason") == "SOURCE_UNAVAILABLE" for t in r["tools"]):
            k = "all_SOURCE_UNAVAILABLE"
        elif all(t.get("result_code") != "ok" for t in r["tools"]):
            k = "no_ok_result(other refusal/no_data/timeout)"
        else:
            k = "has_ok_result"
        cat[k][0] += 1
        cat[k][1] += s
tot = sum(v[1] for v in cat.values())
print(
    f"\n## round categories (seconds approx = that round's model latency + its tool wait), total {tot:.0f}s"
)
for k, (c, s) in sorted(cat.items(), key=lambda x: -x[1][1]):
    print(f"{k:45s} rounds={c:5d} sec={s:6.0f} {100 * s / tot:5.1f}%")
su = sum(
    (r["model"] + r["tool"])
    * sum(t.get("reason") == "SOURCE_UNAVAILABLE" for t in r["tools"])
    / len(r["tools"])
    for o in ops
    for r in o["rounds"]
    if r["tools"]
)
inv = sum(
    (r["model"] + r["tool"])
    * sum(t.get("reason") == "INVALID_PARAMS" for t in r["tools"])
    / len(r["tools"])
    for o in ops
    for r in o["rounds"]
    if r["tools"]
)
print(
    f"fractional SOURCE_UNAVAILABLE {su:.0f}s ({100 * su / tot:.1f}%), INVALID_PARAMS {inv:.0f}s ({100 * inv / tot:.1f}%)"
)
rc = collections.Counter(t[2] for o in ops for t in o["tools"])
print("tool reasons", dict(rc), "total", sum(rc.values()))
print(
    "runs with rejected first report",
    sum(
        any(r["status"] == "response_committed" for r in o["rounds"][:-1]) for o in ops
    ),
)
print(
    "duplicate views skipped (coverage.duplicates_skipped) sum",
    sum(o["dup_skipped"] or 0 for o in ops),
    " repeated tool+query among observations",
    sum(o["dup_obs"] for o in ops),
)


def corr(x, y):
    mx, my = st.mean(x), st.mean(y)
    a = sum((i - mx) * (j - my) for i, j in zip(x, y))
    return round(
        a / (sum((i - mx) ** 2 for i in x) * sum((j - my) ** 2 for j in y)) ** 0.5, 2
    )


w = [o for o in ops if o["rep_bytes"]]
print(
    "final-round latency corr report bytes",
    corr([o["rep_bytes"] for o in w], [o["rounds"][-1]["model"] for o in w]),
    " claims",
    corr([o["claims"] for o in w], [o["rounds"][-1]["model"] for o in w]),
    " claims p50",
    med([o["claims"] for o in w]),
)


# equal-steps buckets
def buck(xs):
    m = collections.defaultdict(list)
    for k, v in xs:
        m[min(k, 16)].append(v)
    return " ".join(f"{k}:{med(v)}({len(v)})" for k, v in sorted(m.items()))


print(
    "\n## seconds by step count  Holmes(llm_calls):",
    buck(
        [
            (h["llm"], h["sec"])
            for h in hol
            if h["llm"] is not None and h["sec"] is not None
        ]
    ),
)
print(
    "##                        OpsPilot(rounds):",
    buck([(o["n"], o["f2c"]) for o in ops]),
)
# per question pairing
oq = collections.defaultdict(list)
hq = collections.defaultdict(list)
for o in ops:
    oq[o["qid"]].append(o)
for h in hol:
    hq[h["qid"]].append(h)
rows = []
for qid, os_ in oq.items():
    hs_ = [h for h in hq.get(qid, []) if h["sec"] is not None]
    if not hs_:
        print("unpaired", qid)
        continue
    r = dict(
        qid=qid,
        no=len(os_),
        nh=len(hs_),
        o=med([o["f2c"] for o in os_]),
        h=med([h["sec"] for h in hs_]),
        orr=med([o["n"] for o in os_]),
        hl=med([h["llm"] for h in hs_]),
        ot=med([len(o["tools"]) for o in os_]),
        ht=med([h["tools"] for h in hs_]),
        fin=med([o["rounds"][-1]["model"] for o in os_]),
        su=round(
            st.mean(
                [sum(t[2] == "SOURCE_UNAVAILABLE" for t in o["tools"]) for o in os_]
            ),
            1,
        ),
        rej=sum(
            any(r["status"] == "response_committed" for r in o["rounds"][:-1])
            for o in os_
        ),
        tok=med([o["tokens"] for o in os_]),
        op=sum(bool(o["passed"]) for o in os_),
        hp=sum(bool(h["passed"]) for h in hs_),
    )
    r["d"] = round(r["o"] - r["h"], 1)
    r["x"] = round(r["o"] / r["h"], 2)
    rows.append(r)
rows.sort(key=lambda r: -r["d"])
print(
    f"\n## paired questions {len(rows)}: median ratio {med([r['x'] for r in rows])}, median diff {med([r['d'] for r in rows])}s, OpsPilot faster {sum(r['d'] < 0 for r in rows)}"
)
print("pooled p50 ratio", round(med([o["f2c"] for o in ops]) / med(hs), 2))
hdr = "qid | O s | H s | diff | x | O rounds | H llm | O tools | H tools | O final-round s | O SU/run | O rejected | O tokens | O pass | H pass"
print(hdr)
for r in rows:
    print(
        " | ".join(
            str(r[k])
            for k in [
                "qid",
                "o",
                "h",
                "d",
                "x",
                "orr",
                "hl",
                "ot",
                "ht",
                "fin",
                "su",
                "rej",
                "tok",
            ]
        )
        + f" | {r['op']}/{r['no']} | {r['hp']}/{r['nh']}"
    )
for qid in sys.argv[3:]:
    if qid.startswith("--"):
        continue
    keys = [k for k in oq if k == qid or k.startswith(qid + "_")]
    for o in [oq[k][0] for k in keys]:
        print(f"\n## rounds {o['qid']} {o['exp']} t{o['trial']}")
        for i, r in enumerate(o["rounds"]):
            print(
                i + 1,
                r["status"][:4],
                round(r["model"], 1),
                round(r["tool"], 1),
                [
                    (t.get("tool"), t.get("reason") or t.get("result_code"))
                    for t in r["tools"]
                ],
            )
