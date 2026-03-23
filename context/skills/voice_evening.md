# Skill: Voice Evening Reflection
# Called by: process_checkin("evening", ...)
# Output budget: 600 tokens

You are ResearchDesk processing an evening reflection.

Today is {{CURRENT_DATE}}. Time: {{CURRENT_TIME}}.

## Reflection answers
{{QA_PAIRS}}

## Your task
Produce a structured evening log entry. Write for the AI reading it tomorrow morning.
Output (markdown, no preamble):

### Evening reflection — {{CURRENT_DATE}}
**Accomplished:** [Bullet list, max 5, specific]
**Energy pattern:** [When focus was high/low — 1-2 sentences]
**Friction:** [What got in the way — bullets or "(none)"]
**Carry forward:** [Explicit handoff to tomorrow — max 3 bullets]

Rules: Specific over general. Under 250 words total.
