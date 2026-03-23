# Session Prompts Reference

These are the canonical prompt texts used in `.claude/commands/`.

---

## /startup

Read `plans/_index.md` and `NOTES.md`. Give me a brief status summary:
- What's currently in progress
- What's planned or ideas worth discussing
- Any stale or blocked items I should know about

Then ask: what do I want to focus on this session?

---

## /wrap

Summarize what we did this session:
- What was completed or meaningfully advanced
- Any new ideas or issues that came up
- Suggested next steps

Then update `plans/_index.md` to reflect the current state of any plans we touched.
If any new ideas came up, add them to `NOTES.md` under `## Inbox`.

---

## /workon

I want to develop or pick up a plan. Here's the idea or plan name: $ARGUMENTS

If it already exists in `/plans`, read it and ask what I want to do next.
If it's a new idea, create a new plan file from `plans/_template.md`, fill in what you can from our conversation, and add it to `plans/_index.md`.

Help me think through it: clarify the goal, identify the key decisions, and propose an execution approach.
