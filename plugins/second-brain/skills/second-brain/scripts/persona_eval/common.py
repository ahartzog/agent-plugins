"""Shared helpers for the persona A/B eval. No third-party imports."""
import json
import os
import subprocess

ROOT = os.environ.get("PERSONA_EVAL_ROOT", "/tmp/persona-eval")

DEFAULTS = {
    "owner": "the owner",
    "persona": "the agent",
    "role": "a personal agent that keeps a knowledge base for its owner",
    "invocation": "",
    "invocation_text": "",
    "session_lines": [],
    "channel": "It is a terminal session on the owner's computer.",
    "allowed_lookups": "web search or fetch for public reference material, where the agent's own rules call for it. "
                       "Never put the user's name or identifying details in a web query.",
    "cases": "cases.json",
    "hide": [],
    "off_limits": [],
    "exclude_globs": ["*.jpg", "*.JPG", "*.jpeg", "*.png", "*.gz", "*.stl", "*.pdf", "*.zip"],
    "today_file": ".brief-today",
    "model": "opus",
    "graders": ["opus", "sonnet"],
    "max_budget_usd": 4,
}


def sh(*args, check=True, **kw):
    return subprocess.run(args, check=check, capture_output=True, text=True, **kw).stdout


def load_config(path=None):
    """Read the suite's config. The knowledge base is the git repository that holds the config file."""
    path = path or os.environ.get("PERSONA_EVAL_CONFIG")
    if not path:
        raise SystemExit("give --config PATH or set PERSONA_EVAL_CONFIG")
    path = os.path.abspath(path)
    cfg = dict(DEFAULTS)
    cfg.update(json.load(open(path)))
    cfg["config_path"] = path
    cfg["kb"] = sh("git", "-C", os.path.dirname(path), "rev-parse", "--show-toplevel").strip()
    cases = cfg["cases"]
    cfg["cases_path"] = cases if os.path.isabs(cases) else os.path.join(os.path.dirname(path), cases)
    for key in ("invocation", "invocation_text"):
        if not cfg[key]:
            raise SystemExit("config needs %r: how the owner starts this agent, and what that invocation tells the session to do" % key)
    return cfg


def load_cases(cfg):
    return json.load(open(cfg["cases_path"]))
