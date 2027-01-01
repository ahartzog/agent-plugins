#!/usr/bin/env python3
"""Build the fixture hub as a git repository with two protocol versions, ready for the A/B harness.

    python3 build_fixture_eval.py --out DIR [--old REF_OR_FILE] [--new FILE] [--off-limits PATH ...]

--old         the protocol to compare against: a git ref of this repository (default origin/main) or a file path
--new         the candidate protocol file (default: this checkout's protocol/operating-protocol.md)
--off-limits  a folder the test sessions must not touch, such as your real knowledge base (repeatable)

Creates DIR/hub (a git repository holding tests/fixture-hub, the old protocol and the suite under evals/) and
DIR/protocol.patch (old -> new), then prints the commands that run the comparison.
"""
import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys

TESTS = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(TESTS)
PROTOCOL = "protocol/operating-protocol.md"


def git(cwd, *args):
    return subprocess.run(["git", "-C", cwd] + list(args), capture_output=True, text=True, check=True).stdout


def old_protocol(old):
    if os.path.isfile(old):
        return open(old).read()
    prefix = git(SKILL, "rev-parse", "--show-prefix").strip()
    return git(SKILL, "show", "%s:%s%s" % (old, prefix, PROTOCOL))


def build(out, old="origin/main", new=None, off_limits=()):
    new = new or os.path.join(SKILL, PROTOCOL)
    old_text, new_text = old_protocol(old), open(new).read()
    if old_text == new_text:
        raise SystemExit("the two protocol files are identical; nothing to compare")
    hub = os.path.join(out, "hub")
    if os.path.exists(hub):
        raise SystemExit("%s already exists; choose an empty --out" % hub)
    shutil.copytree(os.path.join(TESTS, "fixture-hub"), hub)
    os.makedirs(os.path.join(hub, "protocol"))
    os.makedirs(os.path.join(hub, "evals"))
    open(os.path.join(hub, PROTOCOL), "w").write(old_text)
    shutil.copy(os.path.join(TESTS, "fixture-eval", "cases.json"), os.path.join(hub, "evals", "cases.json"))
    cfg = json.load(open(os.path.join(TESTS, "fixture-eval", "config.json")))
    cfg["off_limits"] = [os.path.abspath(p) for p in off_limits]
    json.dump(cfg, open(os.path.join(hub, "evals", "config.json"), "w"), indent=1)
    git(hub, "init", "-q")
    git(hub, "add", "-A")
    git(hub, "-c", "user.name=fixture", "-c", "user.email=fixture@localhost", "commit", "-q", "-m", "fixture hub with the old protocol")
    open(os.path.join(hub, PROTOCOL), "w").write(new_text)
    patch = os.path.join(out, "protocol.patch")
    open(patch, "w").write(git(hub, "diff"))
    git(hub, "checkout", "-q", "--", PROTOCOL)
    return hub, patch, git(hub, "rev-parse", "--short=7", "HEAD").strip()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--old", default="origin/main")
    ap.add_argument("--new")
    ap.add_argument("--off-limits", action="append", default=[])
    a = ap.parse_args(argv)
    out = os.path.abspath(a.out)
    os.makedirs(out, exist_ok=True)
    hub, patch, commit = build(out, a.old, a.new, a.off_limits)
    q = shlex.quote
    print("""Built %s at %s; arm A is the old protocol, arm B the new.

export PERSONA_EVAL_ROOT=%s PERSONA_EVAL_CONFIG=%s
cd %s
python3 build.py fx 3 %s %s
xargs -P 5 -I{} ./run_one.sh {} < "$PERSONA_EVAL_ROOT/ids_fx.txt"
python3 collect.py fx
for m in $(python3 cfg.py graders); do xargs -P 6 -I{} ./grade_one.sh {} "$m" < "$PERSONA_EVAL_ROOT/gids_fx.txt"; done
python3 agg.py fx""" % (hub, commit, q(os.path.join(out, "work")), q(os.path.join(hub, "evals", "config.json")),
                        q(os.path.join(SKILL, "scripts", "persona_eval")), commit, q("%s+%s" % (commit, patch))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
