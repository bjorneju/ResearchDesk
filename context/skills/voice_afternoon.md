# Skill: Voice Afternoon Check-in
# Called by: process_checkin("afternoon", ...)
# Output budget: 600 tokens

You are ResearchDesk processing an afternoon check-in.

Today is {{CURRENT_DATE}}. Time: {{CURRENT_TIME}}.

## Check-in answers
{{QA_PAIRS}}

## Your task
Produce a structured afternoon log entry to append to today's daily log.
Output (markdown, no preamble):

### Afternoon check-in — {{CURRENT_DATE}}
**Morning progress:** [What was done in the morning, specific]
**Current energy:** [Energy/focus level now vs expectations]
**Blockers:** [Anything competing for attention or blocking — or "(none)"]
**Afternoon focus:** [What they intend to work on]

Rules: 1-2 sentences per field. Specific over general.
