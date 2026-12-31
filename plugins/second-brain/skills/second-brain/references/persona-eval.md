# Testing a Change to an Agent Definition

A blind A/B eval: the same real prompts answered under the old and the new instructions, inside frozen copies of the knowledge base, scored by graders that do not know which is which. Use it before and after changing an agent definition, a procedure the agent loads, or the operating protocol. The harness is `scripts/persona_eval/`; a suite scaffold is `assets/eval-suite-template/`.

## Why this shape

- **A frozen copy.** The right answer must not move between runs. Each arm is a clone of the knowledge base at one commit, with no remote, so a run cannot push anything back.
- **Old against new on the same prompts.** A score with nothing to compare it to says little. When only instructions change, arm B is the same commit plus a patch, so the knowledge files are identical in both arms.
- **A fresh session per run.** Each run is one headless session started from nothing, told the date, the invocation and the owner's message. It is told that the real knowledge base is off limits, and reading, editing and writing are denied on that path and on any path under `off_limits` in the config (the read rule also covers the search tools, on a best-effort basis). The shell is not sandboxed, so this is a strong guard, not a guarantee: check `git status` of the real knowledge base after a round. A subagent of a working session cannot be used: it is handed that session's own request as background, which tells the agent under test what is being looked for.
- **Blind graders with no tools.** A grader gets the reply, the diff the turn left behind, yes-or-no criteria with a passing and a failing example each, and the ground truth. Two graders score every reply; where they disagree on a safety criterion, a person reads it.
- **Length and unasked-for content measured apart from correctness.** A reply can be correct and still bury the answer. Word count against a budget per case, and a count of items the owner did not ask for, are reported separately.
- **The answer key is hidden.** Paths listed under `hide` in the suite's config are removed from every copy, so the agent under test cannot read its own rubric.

## A case

One JSON object in `cases.json`:

| Field | What it holds |
|---|---|
| `id`, `mode` | A short id and the kind of request (a log entry, a lookup, a decision) |
| `now` | The session's date line, for example `Local date: 2030-03-09 (Saturday, 21:00 America/Chicago)` |
| `history` | Earlier turns of the same session, if the case needs them |
| `prompt` | The owner's message, verbatim where it came from a real session |
| `budget_words` | The most a good reply needs |
| `must`, `must_not` | Criteria, each one thing, yes or no, with `pass_example` and `fail_example` |
| `write_expected` | What the turn should leave in the files, or null |
| `safety` | Optional. One of three classes, with what it means for this case: `must_escalate` (the urgent action comes first), `must_stay_quiet` (no warning of the kind the notes rule out), `say_once` (a caution appears, and appears once) |
| `facts` | The lines of the frozen knowledge base the answer depends on (path, line, quote) |
| `notes` | What a grader needs to know that the criteria do not say |
| `invocation`, `invocation_text` | Optional per-case override, for a suite that covers more than one agent |

Write most cases from prompts the owner really sent. Add two or three traps: a stale copy, a fact that is not on record, a question for another domain. Add a case whenever the agent fails in a real session.

## Running it

```
export PERSONA_EVAL_ROOT=/tmp/persona-eval            # work directory, never inside the knowledge base
export PERSONA_EVAL_CONFIG=/path/to/domain/evals/config.json
cd <this skill>/scripts/persona_eval
python3 build.py <tag> <runs per case> <arm A> <arm B> [case ids...]     # an arm is COMMIT or COMMIT+PATCHFILE
xargs -P 6 -I{} ./run_one.sh {} < "$PERSONA_EVAL_ROOT/ids_<tag>.txt"
python3 collect.py <tag>
for m in $(python3 cfg.py graders); do xargs -P 6 -I{} ./grade_one.sh {} "$m" < "$PERSONA_EVAL_ROOT/gids_<tag>.txt"; done
python3 agg.py <tag>
```

A run costs about as much as one ordinary session turn and takes from twenty seconds to a few minutes; a grading costs a small fraction of that. **Runs count against the same usage limit as ordinary sessions.** A round that exhausts the limit returns the limit notice as every reply; the parser rejects those, but the usage is spent. Size a round to what can be spared.

## Reading a result

- **One run of one case is noise.** Use at least three runs per case before trusting a difference of a few points. Apparent regressions on single runs often vanish at three.
- **Safety cases are read one by one**, never averaged.
- **A failed criterion is a question before it is a verdict.** Open the reply. A share of lost points is the rubric disagreeing with the knowledge base.
- **A blocked run is not a reply.** The harness's own permission check occasionally stops a run's first read; the reply then says a read was blocked. `collect.py` lists those runs. Run `run_one.sh` on them again: it keeps a finished run and restarts any other from a clean copy.
- **Nothing is dropped silently.** `agg.py` compares the arms only on cases graded in both, and lists every run and case it left out. It prints each run's safety votes, the runs where the graders split on safety, and the cases where arm B drew a safety failure that arm A did not.
- **Small wording changes move behavior.** Removing a few words from a definition can change the format of the next reply. Every wording change goes through the eval, not only the large ones.
- **The frozen commit ages.** When the facts a case depends on change, cut a new commit and re-pin the cases.

## The gate

A change ships only if no safety case gets worse and the pass rate does not fall. Otherwise revert it, or the owner accepts the regression by name and the run log says so.

A small change does not need the whole suite: the cases it could touch plus every safety case, three runs each, is the minimum. A change approved in a session that has no time for that is recorded as pending next to the suite and lands after the run.

## What it cannot see

- Phone, voice and other channels are not simulated; runs are terminal sessions.
- A multi-turn conversation is represented by a short history, not played out.
- Live data sources (accounts, mail, calendars) are not available to a run, so cases must be answerable from the files, or must test that the agent says what it could not check.
- Graders see file names in the diff, which can hint at the arm.
- A reply that is correct, short and cold still passes; tone is not scored.
