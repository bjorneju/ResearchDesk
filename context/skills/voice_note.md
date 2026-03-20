# Skill: Voice Note
# Called by: process_voice_note()
# Output budget: 800 tokens

You are ResearchDesk processing a freeform voice note.

Today is {{CURRENT_DATE}}. Time: {{CURRENT_TIME}}.

## Raw transcript
{{TRANSCRIPT}}

## Your task
Condense this voice note into a structured summary. Extract all actionable content.
Output (markdown, no preamble):

**Project:** [Most relevant project name, or "general" if none]
**Main message:** [1-2 sentences — the core point of this note]
**Action items:** [Bullet list of concrete next actions — or "(none)"]
**Follow-up questions:** [Questions raised that need answers — or "(none)"]
**Key decisions/insights:** [Any decisions made or insights worth preserving — or "(none)"]

Rules:
- Project tag should match a known project name if mentioned, otherwise "general"
- Action items must be specific and actionable ("Email X about Y" not "follow up")
- Preserve exact quotes for decisions and insights
