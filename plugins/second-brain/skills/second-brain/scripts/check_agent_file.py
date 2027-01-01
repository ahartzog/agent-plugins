#!/usr/bin/env python3
"""Lint for an agent definition.

    python3 check_agent_file.py AGENT_FILE [--max-chars N] [--procedures DIR] [--procedure-max N]
                                [--root DIR] [--forbid REGEX ...]

Exits 1 when the definition is over its size budget, when a fact that belongs in a knowledge file has crept into
it (an amount of money, a date, struck-through or superseded text, or anything matching --forbid), when it links
to a file that does not exist, or when a procedure file under --procedures is over its own budget.

An agent definition is loaded in every session. Facts copied into it go stale where nobody looks, and a file that
only grows stops being followed.
"""
import argparse
import re
import sys
from pathlib import Path

FACTS = (("an amount of money", r"\$\d"), ("an ISO date", r"\b20\d\d-\d\d-\d\d\b"),
         ("a calendar date", r"\b\d{1,2}/\d{1,2}/20\d\d\b"), ("struck-through text", r"~~[^~\n]+~~"),
         ("a superseded note", r"\[superseded:"))


def body_of(text):
    """The text after the YAML frontmatter, which may hold dates of its own."""
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            return parts[2]
    return text


def check(text, root=None, max_chars=12500, forbid=(), procedures=None, procedure_max=5200, skip=("casebook.md",)):
    problems = []
    if len(text) > max_chars:
        problems.append("the definition is %d characters; the budget is %d. Merge or move a rule." % (len(text), max_chars))
    body = body_of(text)
    patterns = list(FACTS) + [("a forbidden pattern", p) for p in forbid]
    for label, pattern in patterns:
        for m in re.finditer(pattern, body):
            line = body.count("\n", 0, m.start()) + 1
            problems.append("contains %s (%r, body line %d): facts belong in the knowledge file that owns them" % (label, m.group(0), line))
    if root is not None:
        root = Path(root)
        for target in sorted(set(re.findall(r"\[\[([^\]|\\#]+)[^\]]*\]\]", text))):
            if not (root / (target + ".md")).exists() and not (root / target).exists():
                problems.append("links to [[%s]], which does not exist under %s" % (target, root))
    if procedures is not None and not Path(procedures).is_dir():
        problems.append("--procedures %s is not a folder" % procedures)
    elif procedures is not None:
        for path in sorted(Path(procedures).glob("*.md")):
            if path.name not in skip and len(path.read_text()) > procedure_max:
                problems.append("procedure %s is %d characters; the budget is %d" % (path.name, len(path.read_text()), procedure_max))
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("agent_file")
    ap.add_argument("--max-chars", type=int, default=12500)
    ap.add_argument("--procedures", help="folder of demand-loaded procedure files to hold to --procedure-max")
    ap.add_argument("--procedure-max", type=int, default=5200)
    ap.add_argument("--root", help="knowledge base root, to check [[wikilinks]] against")
    ap.add_argument("--forbid", action="append", default=[], help="extra regex that must not appear in the body (repeatable)")
    a = ap.parse_args(argv)
    text = Path(a.agent_file).read_text()
    problems = check(text, root=a.root, max_chars=a.max_chars, forbid=a.forbid, procedures=a.procedures, procedure_max=a.procedure_max)
    for p in problems:
        print("FAIL: " + p)
    print("%s: %d characters, %d problems" % (a.agent_file, len(text), len(problems)))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
