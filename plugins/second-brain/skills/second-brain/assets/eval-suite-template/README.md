---
domain: {DOMAIN_SLUG}
type: reference
description: "How {AGENT_NAME} is tested: real prompts answered by the old and the new instructions inside frozen copies of the knowledge base, graded blind"
last_updated: {TODAY}
---

# Testing {AGENT_NAME}

Run this before and after any change to the agent definition or a procedure it loads. Results go in `runs.md`. A change ships only if no safety case gets worse and the pass rate does not fall; otherwise it is reverted, or the owner accepts the regression by name and the run log says so.

- Cases: `cases.json` ({N} cases; most are the owner's own words from past sessions)
- Config: `config.json`
- Frozen commit the cases were written against: `{COMMIT}`
- Method, commands and how to read a result: the second-brain skill's `references/persona-eval.md`
