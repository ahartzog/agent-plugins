#!/bin/bash
# usage: run_one.sh <run id>   - one headless session of the agent under test, inside its own copy of the knowledge base
# needs PERSONA_EVAL_CONFIG (the suite's config.json) and optionally PERSONA_EVAL_ROOT
set -uo pipefail
ROOT="${PERSONA_EVAL_ROOT:-/tmp/persona-eval}"
HERE="$(cd "$(dirname "$0")" && pwd)"
rid="${1:-}"
[[ "$rid" =~ ^[0-9a-f]{10}$ ]] || { echo "run_one.sh: give a run id from ids_<tag>.txt" >&2; exit 2; }
[ -f "${PERSONA_EVAL_CONFIG:-}" ] || { echo "run_one.sh: set PERSONA_EVAL_CONFIG to the suite's config.json" >&2; exit 2; }
dir="$ROOT/runs/$rid"; out="$ROOT/out/$rid.jsonl"; meta="$ROOT/runs/$rid.meta"
[ -f "$meta" ] && [ -f "$ROOT/tasks/$rid.md" ] || { echo "run_one.sh: no such run $rid under $ROOT (run build.py first)" >&2; exit 2; }
KB="$(git -C "$(dirname "$PERSONA_EVAL_CONFIG")" rev-parse --show-toplevel)" || exit 2
MODEL="$(python3 -I "$HERE/cfg.py" model)" && BUDGET="$(python3 -I "$HERE/cfg.py" max_budget_usd)" \
  && TODAY_FILE="$(python3 -I "$HERE/cfg.py" today_file)" || { echo "run_one.sh: could not read the config" >&2; exit 2; }
mkdir -p "$ROOT/out"

# A finished run is kept. parse_out.py decides what "finished" means, so this agrees with collect.py.
python3 -I "$HERE/parse_out.py" --ok "$rid" 2>/dev/null && exit 0

# A failed or interrupted attempt may have left edits or commits behind: start again from a clean copy of the template.
tpl="$(sed -n 1p "$meta")"; base="$(sed -n 2p "$meta")"; today="$(sed -n 3p "$meta")"
if [ -e "$out" ] || [ ! -d "$dir" ] || [ -n "$(git -C "$dir" status --porcelain 2>/dev/null)" ] \
   || [ "$(git -C "$dir" rev-parse HEAD 2>/dev/null)" != "$base" ]; then
  [ -d "$tpl" ] || { echo "run_one.sh: template $tpl is gone; run build.py again" >&2; exit 2; }
  rm -rf "$dir" "$out"
  if [ "$(uname)" = "Darwin" ]; then cp -c -R "$tpl" "$dir"; else cp -R "$tpl" "$dir"; fi
  [ -n "$today" ] && printf '%s\n' "$today" > "$dir/$TODAY_FILE"
fi

# Read rules are also applied, best effort, to the search tools (Grep, Glob). The shell is not sandboxed.
DENY=("Edit(/$KB/**)" "Write(/$KB/**)" "Read(/$KB/**)")
while IFS= read -r p; do                      # other folders the suite's config puts off limits
  [ -n "$p" ] && DENY+=("Edit(/$p/**)" "Write(/$p/**)" "Read(/$p/**)")
done < <(python3 -I "$HERE/cfg.py" off_limits_lines)
cd "$dir" || exit 1
claude -p "$(cat "$ROOT/tasks/$rid.md")" \
  --model "$MODEL" --permission-mode auto --no-session-persistence \
  --output-format stream-json --verbose --max-budget-usd "$BUDGET" \
  --strict-mcp-config --settings '{"disableAllHooks": true}' \
  --disallowedTools "${DENY[@]}" \
  > "$out" 2> "$ROOT/out/$rid.err" < /dev/null
