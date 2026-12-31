#!/bin/bash
# usage: grade_one.sh <run id> <model>   - one blind grading of one reply, in a clean session with no tools
set -uo pipefail
ROOT="${PERSONA_EVAL_ROOT:-/tmp/persona-eval}"
HERE="$(cd "$(dirname "$0")" && pwd)"
rid="${1:-}"; model="${2:-}"
[ -n "$rid" ] && [ -n "$model" ] || { echo "usage: grade_one.sh <run id> <model>" >&2; exit 2; }
packet="$ROOT/grading/$rid.md"; out="$ROOT/graded/$rid.$model.json"
[ -s "$packet" ] || { echo "grade_one.sh: no packet for $rid (run collect.py first)" >&2; exit 2; }
mkdir -p "$ROOT/graded" "$ROOT/gcwd"
# keep a grading only when it holds a structured result; an empty or failed one is graded again
python3 -I -c 'import json,sys; sys.exit(0 if json.load(open(sys.argv[1])).get("structured_output") else 1)' "$out" 2>/dev/null && exit 0
cd "$ROOT/gcwd" || exit 1
claude -p "$(cat "$packet")" \
  --model "$model" --tools "" --disable-slash-commands --strict-mcp-config --no-session-persistence \
  --output-format json --json-schema "$(cat "$HERE/schema.json")" --max-budget-usd 2 \
  --settings '{"disableAllHooks": true}' \
  --system-prompt "You are a strict, literal grader of one reply written by an AI agent for its owner. You judge only against the written criteria in the packet. You never guess which version of the agent wrote the reply. Return only the structured result." \
  > "$out" 2> "$ROOT/graded/$rid.$model.err" < /dev/null
