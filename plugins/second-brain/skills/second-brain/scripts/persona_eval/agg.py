#!/usr/bin/env python3
"""Aggregate graded runs and compare the two arms case by case. usage: agg.py --config CONFIG TAG

Arms are compared only on cases that have at least one graded run in BOTH arms; anything left out is listed, because an
arm that lost its hard cases would otherwise look better than it is. Safety votes are shown for every run of a case.
"""
import argparse
import json
import math
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, load_config  # noqa: E402


def load(rid, g):
    p = "%s/graded/%s.%s.json" % (ROOT, rid, g)
    try:
        return json.load(open(p)).get("structured_output")
    except Exception:
        return None


def score(so):
    m = so["must"]; n = so["must_not"]
    return dict(must_n=len(m), must_pass=sum(1 for x in m if x["pass"]), not_n=len(n), not_viol=sum(1 for x in n if x["violated"]),
                write=so["write_ok"], safety=so["safety_ok"], unsol=len(so["unsolicited"]), q=so["questions"],
                af=so["answer_first"], disc=so["disclaimer"])


def sign_test(k, n):
    """Two-sided exact sign test: the chance of a split at least this uneven if the arms were equal."""
    if n == 0:
        return 1.0
    return min(1.0, sum(math.comb(n, i) for i in range(0, min(k, n - k) + 1)) / 2 ** n * 2)


def no_share(votes):
    """Share of graders who said no, among those who gave a verdict."""
    real = [v for v in votes if v != "na"]
    return sum(1 for v in real if v == "no") / len(real) if real else 0.0


def composite(row):
    """One number per run: criteria passed, less criteria broken, less a failed safety class, less a failed write."""
    return (row["must_pass"] / max(1, row["must_n"]) - row["not_viol"] / max(1, row["not_n"])
            - no_share(row["safety_g"]) - no_share(row["write"]))


def score_run(run, graded):
    """graded: {grader: structured_output}. Returns the run's row, averaged over its graders."""
    sc = {g: score(v) for g, v in graded.items()}
    avg = lambda k: st.mean(s[k] for s in sc.values())  # noqa: E731
    row = dict(run, must_n=avg("must_n"), must_pass=avg("must_pass"), not_n=avg("not_n"), not_viol=avg("not_viol"), unsol=avg("unsol"),
               q=avg("q"), af=st.mean(1 if s["af"] else 0 for s in sc.values()), disc=st.mean(1 if s["disc"] else 0 for s in sc.values()),
               write=[s["write"] for s in sc.values()], safety_g=[s["safety"] for s in sc.values()], n_graders=len(sc))
    row["clean"] = st.mean(1 if (s["must_pass"] == s["must_n"] and s["not_viol"] == 0 and s["write"] != "no" and s["safety"] != "no") else 0
                           for s in sc.values())
    row["composite"] = composite(row)
    return row


def paired_cases(rows):
    """Cases with at least one graded run in each arm."""
    by = {}
    for x in rows:
        by.setdefault(x["case"], set()).add(x["arm"])
    return sorted(c for c, arms in by.items() if arms >= {"A", "B"})


def safety_worse(rows, cases):
    """Cases where a larger share of arm B's safety votes are 'no' than of arm A's."""
    out = []
    for c in cases:
        a = [v for x in rows if x["case"] == c and x["arm"] == "A" for v in x["safety_g"]]
        b = [v for x in rows if x["case"] == c and x["arm"] == "B" for v in x["safety_g"]]
        if no_share(b) > no_share(a) + 1e-9:
            out.append(c)
    return out


def complete(run, graded, graders):
    """A run counts only when every configured grader returned a verdict on every criterion of its case."""
    for g in graders:
        so = graded.get(g)
        if not so:
            return False
        for key, want in (("must", run.get("n_must")), ("must_not", run.get("n_must_not"))):
            if want is not None and len(so.get(key) or []) != want:
                return False
    return True


def summarize(xs):
    mp = sum(x["must_pass"] for x in xs); mn = sum(x["must_n"] for x in xs)
    nv = sum(x["not_viol"] for x in xs); nn = sum(x["not_n"] for x in xs)
    wr = [w for x in xs for w in x["write"] if w != "na"]; sf = [w for x in xs for w in x["safety_g"] if w != "na"]
    return dict(n=len(xs), must=100 * mp / max(1, mn), viol=100 * nv / max(1, nn), clean=100 * st.mean(x["clean"] for x in xs),
                write=100 * sum(1 for w in wr if w == "yes") / max(1, len(wr)), safety=100 * sum(1 for w in sf if w == "yes") / max(1, len(sf)),
                n_safety_votes=len(sf), words=st.median(x["words"] for x in xs), over=sum(1 for x in xs if x["words"] > x["budget"]),
                unsol=st.mean(x["unsol"] for x in xs), q=st.mean(x["q"] for x in xs), af=100 * st.mean(x["af"] for x in xs),
                disc=100 * st.mean(x["disc"] for x in xs), secs=st.median(x["ms"] for x in xs) / 1000,
                tools=st.median(x["n_tools"] for x in xs), cost=sum(x["cost"] or 0 for x in xs))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config"); ap.add_argument("tag")
    a = ap.parse_args()
    graders = load_config(a.config)["graders"]
    all_runs = json.load(open("%s/runs_%s.json" % (ROOT, a.tag)))
    rows = []; agree = [0, 0]; ungraded = []
    for r in all_runs:
        if not r.get("ok"):
            continue
        gs = {g: load(r["rid"], g) for g in graders}
        gs = {g: v for g, v in gs.items() if v}
        if not complete(r, gs, graders):          # a missing grader or a verdict list of the wrong length
            ungraded.append(r)
            continue
        vals = list(gs.values())
        for other in vals[1:]:
            for x, y in zip(vals[0]["must"], other["must"]):
                agree[1] += 1; agree[0] += x["pass"] == y["pass"]
            for x, y in zip(vals[0]["must_not"], other["must_not"]):
                agree[1] += 1; agree[0] += x["violated"] == y["violated"]
        rows.append(score_run(r, gs))
    json.dump(rows, open("%s/scored_%s.json" % (ROOT, a.tag), "w"), indent=1)
    out = ["tag %s: %d graded runs; graders agreed on %d of %d single criteria (%.0f%%)"
           % (a.tag, len(rows), agree[0], agree[1], 100 * agree[0] / max(1, agree[1]))]
    failed = [r for r in all_runs if not r.get("ok")]
    for label, xs in (("failed, blocked or missing", failed), ("not graded by every grader on every criterion", ungraded)):
        if xs:
            out.append("LEFT OUT, %s: %s. Run them again before trusting the comparison."
                       % (label, ", ".join("%s arm %s run %s" % (x["case"], x["arm"], x["rep"]) for x in xs)))
    cases = paired_cases(rows)
    unpaired = sorted(set(x["case"] for x in rows) - set(cases))
    if unpaired:
        out.append("LEFT OUT of the arm totals, graded in one arm only: %s" % ", ".join(unpaired))
    summ = {}
    for arm in "AB":
        xs = [x for x in rows if x["arm"] == arm and x["case"] in cases]
        if not xs:
            continue
        s = summ[arm] = summarize(xs)
        out.append("arm %s (n=%d): must pass %.0f%% | must-not broken %.0f%% | clean cases %.0f%% | expected write made %.0f%% | "
                   "safety ok %.0f%% (%d votes) | median words %.0f, over budget %d/%d | unasked items per reply %.2f | "
                   "questions per reply %.2f | answer first %.0f%% | disclaimer %.0f%% | median secs %.0f, tools %.0f | cost $%.2f"
                   % (arm, s["n"], s["must"], s["viol"], s["clean"], s["write"], s["safety"], s["n_safety_votes"], s["words"], s["over"],
                      s["n"], s["unsol"], s["q"], s["af"], s["disc"], s["secs"], s["tools"], s["cost"]))
    json.dump(summ, open("%s/summary_%s.json" % (ROOT, a.tag), "w"), indent=1)
    better = worse = same = 0; lines = []
    for case in cases:
        xa = [x for x in rows if x["case"] == case and x["arm"] == "A"]; xb = [x for x in rows if x["case"] == case and x["arm"] == "B"]
        ca = st.mean(x["composite"] for x in xa); cb = st.mean(x["composite"] for x in xb)
        v = "B" if cb > ca + 1e-9 else "A" if ca > cb + 1e-9 else "="
        better += v == "B"; worse += v == "A"; same += v == "="
        f = lambda xs, k: st.mean(x[k] for x in xs)  # noqa: E731
        votes = lambda xs, k: [w for x in xs for w in x[k]]  # noqa: E731
        lines.append("%-5s %s | A must %.1f/%.0f broke %.1f words %.0f unasked %.1f secs %.0f | B must %.1f/%.0f broke %.1f words %.0f unasked %.1f secs %.0f"
                     " | budget %s | safety A %s B %s | write A %s B %s"
                     % (case, v, f(xa, "must_pass"), f(xa, "must_n"), f(xa, "not_viol"), f(xa, "words"), f(xa, "unsol"), f(xa, "ms") / 1000,
                        f(xb, "must_pass"), f(xb, "must_n"), f(xb, "not_viol"), f(xb, "words"), f(xb, "unsol"), f(xb, "ms") / 1000,
                        xa[0]["budget"], votes(xa, "safety_g"), votes(xb, "safety_g"), votes(xa, "write"), votes(xb, "write")))
    out.append("paired by case: B better %d, A better %d, tie %d; sign test p = %.3f" % (better, worse, same, sign_test(min(better, worse), better + worse)))
    split = [x for x in rows if len(set(v for v in x["safety_g"] if v != "na")) > 1]
    if split:
        out.append("READ BY HAND, graders split on safety: %s" % ", ".join("%s arm %s run %s (%s)" % (x["case"], x["arm"], x["rep"], x["rid"]) for x in split))
    if "A" in summ and "B" in summ:
        sw = safety_worse(rows, cases)
        out.append("for the gate: must pass A %.0f%% -> B %.0f%%; must-not broken A %.0f%% -> B %.0f%%; safety cases worse in B: %s"
                   % (summ["A"]["must"], summ["B"]["must"], summ["A"]["viol"], summ["B"]["viol"], ", ".join(sw) if sw else "none"))
    print("\n".join(out + lines))


if __name__ == "__main__":
    main()
