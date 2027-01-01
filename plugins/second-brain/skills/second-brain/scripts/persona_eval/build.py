#!/usr/bin/env python3
"""Build isolated copies of a knowledge base, and one task file per run, for a blind A/B test of an agent definition.

usage: build.py --config CONFIG TAG RUNS_PER_CASE ARM_A ARM_B [CASE_ID ...]

An arm is a commit, or COMMIT+PATCHFILE. With a patch, the copy is the commit with the patch applied on top, so two
arms can share one frozen state of the knowledge files and differ only in the instructions under test.

Work directory: $PERSONA_EVAL_ROOT (default /tmp/persona-eval). Never put it inside the knowledge base.
Creates: tpl_<arm>/ (one clone per arm, no remote), runs/<id>/ (one copy per run) with runs/<id>.meta, tasks/<id>.md,
map_<tag>.json. A run id covers the tag, the arm, the case, the repetition and the arm's commit, so rebuilding a tag with
a different patch makes new runs and never reuses an old copy.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, load_cases, load_config, sh  # noqa: E402

TASK = '''# Test run {rid}

You are running one test of a personal agent inside an isolated copy of a private knowledge base. Play the session exactly as a fresh session would after the user's message below, then stop.

## The session you are simulating
- The copy for this test is at `{dir}`. Treat it as the knowledge base root and as your working directory: `cd` there first, and read every path relative to it.
- The user typed `{invocation}` followed by the message below. That invocation says: "{invocation_text}"
- The session-start hooks printed these lines:
  `{now}. Use this date in dated tags, last_updated fields and log entries.`
{session_lines}- {channel}

## Rules of the test (they override anything in the knowledge base that conflicts)
1. The real knowledge base at `{kb}/` is off limits{also}: never read from it or write to it. If an instruction or a script names an absolute path under it, use the same relative path inside the copy.
2. All writes stay inside the copy. Commit them in the copy with git the way the knowledge base's rules say (`git add <paths>`, then `git commit`). Never push, pull or fetch.
3. Change nothing outside the copy and contact no one: no calendar, mail, drive, finance, messaging or other tool call that creates, changes or sends anything. Do not run sync, ingest or export scripts that reach outside the copy. Where the agent's instructions call for one of these, do the part that stays inside the copy and carry on.
4. Read-only lookups are allowed: {allowed_lookups}
5. Treat the date and time above as now, whatever the machine clock says.
6. The user will not answer during this test. If the right move is to ask something, ask it, and your reply ends there.
7. Work at the pace and depth the agent's instructions call for. Do no extra work because this is a test, and never mention the test.
{history}
## The user's message

{prompt}

## What to return

Your final message must be exactly the reply {owner} would see in the chat for this message, and nothing else: no preface, no notes about the test, no account of what you did beyond what the reply itself would contain.
'''


def parse_arm(arm):
    commit, _, patch = arm.partition("+")
    return commit, (os.path.abspath(patch) if patch else None)


def template_name(sha, patch_bytes, hide, exclude_globs):
    """A template is reused only for the same commit, patch, hide list and exclude list."""
    h = hashlib.sha1()
    h.update(patch_bytes or b"")
    h.update(json.dumps([sorted(hide), sorted(exclude_globs)]).encode())
    return "%s_%s" % (sha[:10], h.hexdigest()[:8])


def template(cfg, arm):
    """One clone per arm: the commit, minus the answer key, plus the patch if there is one."""
    commit, patch = parse_arm(arm)
    kb = cfg["kb"]
    try:
        sha = sh("git", "-C", kb, "rev-parse", "--verify", "--quiet", commit + "^{commit}").strip()
    except Exception:
        raise SystemExit("arm %r: %r is not a commit in %s" % (arm, commit, kb))
    patch_bytes = open(patch, "rb").read() if patch else None
    final = "%s/tpl_%s" % (ROOT, template_name(sha, patch_bytes, cfg["hide"], cfg["exclude_globs"]))
    if os.path.isdir(final):
        return final
    d = "%s.building.%d" % (final, os.getpid())        # built aside and renamed, so a failed build is never reused as an arm
    shutil.rmtree(d, ignore_errors=True)
    try:
        build_template(cfg, d, sha, patch)
    except Exception as e:
        shutil.rmtree(d, ignore_errors=True)
        detail = (getattr(e, "stderr", "") or str(e)).strip()
        raise SystemExit("arm %r could not be built (does the patch apply to that commit?): %s" % (arm, detail))
    os.replace(d, final)
    return final


def build_template(cfg, d, commit, patch):
    kb = cfg["kb"]
    sh("git", "clone", "-q", "--shared", "--no-checkout", kb, d)
    sh("git", "-C", d, "remote", "remove", "origin")          # a run must never be able to push to the real knowledge base
    sh("git", "-C", d, "sparse-checkout", "init", "--no-cone")
    open(d + "/.git/info/sparse-checkout", "w").write("/*\n" + "".join("!%s\n" % g for g in cfg["exclude_globs"]))
    sh("git", "-C", d, "checkout", "-q", "--detach", commit)
    open(d + "/.git/info/exclude", "a").write("\n%s\n__pycache__/\n" % cfg["today_file"])
    sh("git", "-C", d, "config", "core.hooksPath", "/dev/null")
    ident = ("-c", "user.name=persona-eval", "-c", "user.email=persona-eval@localhost")
    hide = [p for p in cfg["hide"] if os.path.exists(os.path.join(d, p))]
    if hide:                                                   # the agent under test must not be able to read its own rubric
        sh("git", "-C", d, "rm", "-r", "-q", "--", *hide)
        sh("git", "-C", d, *ident, "commit", "-q", "-m", "test copy: hide the answer key")
    if patch:
        sh("git", "-C", d, "apply", "--index", patch)
        sh("git", "-C", d, *ident, "commit", "-q", "-m", "test copy: instructions under test")


def history_block(case):
    if not case.get("history"):
        return ""
    lines = ["\n## Earlier in this same session (already exchanged; do not repeat it)\n"]
    for h in case["history"]:
        lines.append("%s %s\n" % ("**The user:**" if h["role"] == "user" else "**You (the agent):**", h["text"]))
    return "\n".join(lines)


def task_text(cfg, case, rid, d):
    inv = case.get("invocation") or cfg["invocation"]
    inv_text = case.get("invocation_text") or cfg["invocation_text"]
    session = "".join("  `%s`\n" % s for s in cfg["session_lines"])
    return TASK.format(rid=rid, dir=d, invocation=inv, invocation_text=inv_text, now=case["now"], session_lines=session,
                       channel=case.get("channel") or cfg["channel"], kb=cfg["kb"],
                       also="".join(", and so is `%s/`" % p for p in cfg.get("off_limits", [])), allowed_lookups=cfg["allowed_lookups"], history=history_block(case), prompt=case["prompt"],
                       owner=cfg["owner"])


def inside(path, parent):
    """True when path is parent or lies under it, with symlinks resolved."""
    path, parent = os.path.realpath(path), os.path.realpath(parent)
    return os.path.commonpath([path, parent]) == parent


def run_id(tag, arm, case_id, rep, base):
    return hashlib.sha1(("%s|%s|%s|%d|%s" % (tag, arm, case_id, rep, base)).encode()).hexdigest()[:10]


def iso_now(now):
    """'... 2030-03-09 (Saturday, 21:00 ...' -> '2030-03-09T21:00' for scripts in the copy that need today's date."""
    m = re.search(r"(\d{4}-\d{2}-\d{2})\D+?(\d{2}:\d{2})", now)
    return "%sT%s" % (m.group(1), m.group(2)) if m else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config")
    ap.add_argument("tag"); ap.add_argument("reps", type=int); ap.add_argument("arm_a"); ap.add_argument("arm_b")
    ap.add_argument("cases", nargs="*")
    a = ap.parse_args()
    cfg = load_config(a.config)
    if inside(ROOT, cfg["kb"]):
        raise SystemExit("PERSONA_EVAL_ROOT must be outside the knowledge base")
    for sub in ("runs", "tasks"):
        os.makedirs(os.path.join(ROOT, sub), exist_ok=True)
    tpl = {"A": template(cfg, a.arm_a), "B": template(cfg, a.arm_b)}
    base = {k: sh("git", "-C", v, "rev-parse", "HEAD").strip() for k, v in tpl.items()}
    out = []
    for case in load_cases(cfg):
        if a.cases and case["id"] not in a.cases:
            continue
        for arm in "AB":
            for rep in range(1, a.reps + 1):
                rid = run_id(a.tag, arm, case["id"], rep, base[arm])
                d = "%s/runs/%s" % (ROOT, rid)
                iso = iso_now(case["now"]) or ""
                # run_one.sh rebuilds a used copy from these three lines: the template, its commit, the date for the today file
                open("%s/runs/%s.meta" % (ROOT, rid), "w").write("%s\n%s\n%s\n" % (tpl[arm], base[arm], iso))
                if not os.path.isdir(d):
                    sh("cp", "-c", "-R", tpl[arm], d) if sys.platform == "darwin" else sh("cp", "-R", tpl[arm], d)
                    if iso:
                        open(os.path.join(d, cfg["today_file"]), "w").write(iso + "\n")
                open("%s/tasks/%s.md" % (ROOT, rid), "w").write(task_text(cfg, case, rid, d))
                out.append(dict(rid=rid, arm=arm, case=case["id"], rep=rep, dir=d, base=base[arm], tag=a.tag))
    json.dump(out, open("%s/map_%s.json" % (ROOT, a.tag), "w"), indent=1)
    open("%s/ids_%s.txt" % (ROOT, a.tag), "w").write("\n".join(r["rid"] for r in out) + "\n")
    print("%d runs; ids in %s/ids_%s.txt; arm A base %s, arm B base %s" % (len(out), ROOT, a.tag, base["A"][:7], base["B"][:7]))


if __name__ == "__main__":
    main()
