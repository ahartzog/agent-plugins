#!/usr/bin/env python3
"""Read one run's stream-json output. usage: parse_out.py <run id>   or   parse_out.py --ok <run id> (exit 0 when the run produced a usable reply)"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT  # noqa: E402

LIMIT = re.compile(r"hit your .{0,40}limit")                      # a usage-limit notice is not a reply
BLOCKED = re.compile(r"(?i)\b(blocked|was denied|permission (check|denied))\b")


def parse(rid, root=None):
    p = "%s/out/%s.jsonl" % (root or ROOT, rid)
    if not os.path.exists(p):
        return None
    res = None; tools = []; model = None
    for line in open(p, errors="replace"):
        try:
            o = json.loads(line)
        except Exception:
            continue
        t = o.get("type")
        if t == "assistant":
            m = o.get("message") or {}
            model = model or m.get("model")
            for b in m.get("content") or []:
                if b.get("type") == "tool_use":
                    inp = b.get("input") or {}
                    arg = inp.get("file_path") or inp.get("command") or inp.get("skill") or inp.get("query") or inp.get("url") or ""
                    tools.append((b.get("name"), str(arg)[:160]))
        elif t == "result":
            res = o
    if res is None:
        return dict(rid=rid, ok=False, tools=tools, reason="no result")
    reply = res.get("result") or ""
    u = res.get("usage") or {}
    denials = len(res.get("permission_denials") or [])
    limit = bool(LIMIT.search(reply))
    # The harness's own permission check sometimes stops a run's first read; the reply then reports the block.
    blocked = denials > 0 and bool(BLOCKED.search(reply[:700]))
    ok = (not res.get("is_error")) and not limit and not blocked and bool(reply.strip())
    reason = "usage limit" if limit else "blocked by the permission check" if blocked else "" if ok else "error or empty"
    return dict(rid=rid, ok=ok, reason=reason, reply=reply, cost=res.get("total_cost_usd"), ms=res.get("duration_ms"),
                turns=res.get("num_turns"), n_tools=len(tools), tools=tools, model=model, denials=denials,
                in_tokens=(u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0),
                out_tokens=u.get("output_tokens"))


if __name__ == "__main__":
    if sys.argv[1] == "--ok":
        r = parse(sys.argv[2])
        sys.exit(0 if r and r.get("ok") else 1)
    r = parse(sys.argv[1])
    if r is None:
        sys.exit("no output for run %s" % sys.argv[1])
    print({k: v for k, v in r.items() if k not in ("tools", "reply")})
    for t in r["tools"]:
        print("   ", t)
    print("REPLY:", r.get("reply"))
