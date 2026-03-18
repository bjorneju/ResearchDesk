# ResearchDesk — Context Management & Agent Architecture

This document explains the core challenge of keeping an AI assistant useful over months of
daily use, and describes the architecture that solves it. Read this before building.
It directly informs how Sessions 4 and 5 are implemented.

---

## The Problem: Context Rot

Most AI assistant projects fail in one of two ways over time:

**1. Context explosion:** You keep feeding the AI more and more — all your emails, all
your notes, all your chat history — until the context window is full, responses become
slow and expensive, and the AI starts "forgetting" things at the start of the window.

**2. Context amnesia:** You start fresh every day with no memory. The assistant is sharp
but knows nothing about your actual situation. Every morning you're re-explaining your
projects, your goals, your blockers.

ResearchDesk solves this with a structured layered memory architecture combined with
a daily context assembly step that keeps the total context lean, structured, and current.

---

## The Solution: Layered Memory + Daily Assembly

### Core Principle
**The AI never sees everything. It sees a carefully curated summary of everything.**

Every morning, a `context_builder.py` script runs and assembles the system prompt
from five distinct layers. Each layer has a strict token budget. The assembled context
is always under ~5,000 tokens — leaving the full conversation window free for the
actual briefing and chat.

---

## The Five Memory Layers

### Layer 1 — Bedrock (long_term.md)
**Budget: ~800 tokens (~600 words)**
**Updated by: You, manually, occasionally**

This is what never changes week-to-week: who you are, your role, your research areas,
your work style, your long-term goals, your key collaborators. It's the "permanent RAM"
of the assistant.

Rule: If it's true today and will be true in 6 months, it belongs here.
Rule: If it changes more than once a month, it does NOT belong here.

Examples of what belongs:
- "I am a postdoc in computational neuroscience at [institution]"
- "I have a weekly lab meeting on Tuesdays at 2pm"
- "My long-term goal is to secure an independent faculty position"
- "I prefer to do deep work before noon"

Examples of what does NOT belong here:
- "I'm currently analyzing dataset X" (that's Layer 2)
- "I need to submit my rebuttal by Friday" (that's Layer 3)

---

### Layer 2 — Project Status (projects_status.md)
**Budget: ~1,500 tokens (~1,100 words)**
**Updated by: The EOD flow (auto), reviewed by you weekly**

One section per active project. This is updated automatically at the end of each day
by the EOD summarization skill. You review it weekly for accuracy.

The key discipline here is **archiving completed projects**. When a project is done,
move its section to a separate `memory/archive/` file. Keep projects_status.md lean.

A project section should answer four questions in ~4–6 bullet points:
- What is this project? (one sentence)
- Where are we right now?
- What's the next concrete milestone?
- What's blocking progress?

---

### Layer 3 — Task List (master_tasks.md)
**Budget: ~800 tokens (~600 words)**
**Updated by: The app (via Claude), reviewed by you daily**

The live task list. Updated during chat (when you say "add this to my list") and by
the EOD flow. You review it every morning as part of the briefing.

The key discipline here is **never letting SOMEDAY grow unbounded**. If SOMEDAY has
more than 10 items, archive the oldest ones to a `tasks/backlog.md` file.

---

### Layer 4 — Recent Activity (daily_logs/)
**Budget: ~600 tokens (~450 words)**
**Updated by: The EOD flow (auto)**
**Included: last 3 days only**

Daily log files are auto-generated at the end of each day. The context builder reads
the last 3 days. Anything older is not included in the morning context.

This layer gives the assistant short-term continuity: it knows what you did yesterday
and the day before, so it can give you a meaningful "continuation" each morning rather
than treating every day as a blank slate.

The log entries are concise (200–300 words each). They cover:
- What was actually accomplished
- Key decisions made
- Anything to carry forward explicitly
- Status updates on any projects

---

### Layer 5 — Live Data (fetched each morning)
**Budget: ~1,000 tokens**
**Updated by: Live API calls at morning briefing time**

Fetched fresh every morning:
- Google Calendar: today's events + tomorrow's events
- Gmail: last 48 hours of starred/flagged emails (summaries only)

This layer is not stored — it's fetched and discarded each day. It ensures the
assistant always has today's actual schedule and any urgent incoming items.

---

## The Context Assembly Process

Every morning when you click [Generate Briefing], this sequence runs:

```
1. context_builder.py reads Layer 1 (long_term.md)
2. context_builder.py reads Layer 2 (projects_status.md)
3. context_builder.py reads Layer 3 (master_tasks.md)
4. context_builder.py reads Layer 4 (last 3 daily log files)
5. calendar_service.py fetches today's + tomorrow's calendar events
6. gmail_service.py fetches flagged emails from last 48h
7. context_builder.py assembles all layers into a structured system prompt
8. context_builder.py checks token budgets and warns if any layer is too large
9. The assembled system prompt is stored in memory (not on disk) for the session
10. anthropic_service.py is called with this system prompt + "Good morning, briefing please"
```

Total assembled context: ~4,500–5,500 tokens
Morning briefing response: ~1,500–2,000 tokens
Remaining conversation window: ~190,000+ tokens (ample for a full day of chat)

---

## The Skill Architecture

Rather than one monolithic Claude call that tries to do everything, ResearchDesk uses
**skill functions** — separate, focused Claude calls each with a minimal context.

Each skill function in `services/anthropic_service.py` is a standalone call:

### Skill: generate_morning_briefing()
- Input: full assembled system prompt (~5,000 tokens)
- Task: produce structured morning brief
- Output: markdown briefing with sections for status, urgent items, goals
- Token budget: 2,000 output tokens

### Skill: generate_schedule()
- Input: task list + calendar events only (~800 tokens)
- Task: produce a time-blocked schedule for the day
- Output: formatted schedule with specific time blocks
- Token budget: 800 output tokens
- Note: intentionally has NO access to emails or project details — it only needs tasks + calendar

### Skill: chat()
- Input: full system prompt + conversation history
- Task: respond to user's message
- Output: response
- Token budget: 1,500 output tokens
- Note: system prompt is rebuilt from files on every call — this means context stays
  current even mid-conversation (if you update a task, the next chat response knows)

### Skill: update_task_list()
- Input: current task list + one natural language instruction (~1,000 tokens total)
- Task: rewrite the task list applying the instruction
- Output: new master_tasks.md content
- Token budget: 800 output tokens
- Note: no calendar, no emails, no projects — just the task list

### Skill: generate_daily_summary()
- Input: today's chat history (~variable, could be large)
- Task: extract a 300-word daily log entry
- Output: structured daily log
- Token budget: 400 output tokens
- Note: this skill sees the MOST context (full chat history) but produces the LEAST
  output — it's distillation, not generation

### Skill: extract_project_updates()
- Input: today's chat history + current projects_status.md
- Task: update project status sections where discussed
- Output: updated projects_status.md
- Token budget: 1,500 output tokens

### Skill: generate_weekly_summary() [Fridays only]
- Input: last 7 daily logs
- Task: synthesize a weekly summary
- Output: markdown weekly review
- Token budget: 1,000 output tokens

---

## How This Prevents "Going Off the Rails"

### Problem 1: Chat history grows through the day
**Solution:** Chat history is stored in the browser's sessionStorage. It is sent with
every chat request but is NOT persisted to files. At end of day, the EOD skills
distill the important parts into the memory layers. The next morning, the chat starts
fresh. The "important stuff" is in the memory layers; the "conversation detail" is gone.

This is intentional and desirable. You don't need to remember every word you said to
your assistant — you need to remember the decisions and outcomes.

### Problem 2: Projects_status.md grows over time
**Solution:**
1. The EOD skill only updates sections where the project was actually discussed — it
   doesn't pad or expand other sections
2. You do a weekly review and archive completed projects
3. The context health check warns you when Layer 2 is near its budget

### Problem 3: Claude Code sessions grow in complexity
**Solution:** This is a build-time problem, not a runtime problem. Handle it by:
- Never asking Claude Code to work across more than one session's scope at a time
- Starting each new Claude Code session with a fresh prompt (from 01_claude_code_prompts.md)
- Providing current file contents in the session prompt when fixing bugs

### Problem 4: The assistant loses coherence over months
**Solution:** The long_term.md bedrock layer. Because every single day starts with
the same bedrock profile, the assistant's "personality" and "knowledge of you" is
perfectly consistent. It never "drifts" because it's reading from structured files,
not trying to remember from previous conversations.

---

## Memory Hygiene: A Monthly Routine

Once a month (15 minutes), do the following:

1. **Review long_term.md**
   Is everything still accurate? Has your role changed? New major collaborators? 
   New long-term goals? Remove anything outdated.

2. **Archive completed projects**
   In projects_status.md, identify anything with status "Completed" or "Published".
   Create `memory/archive/projects_YYYY.md` and move those sections there.

3. **Clean the task list**
   Remove completed items older than 2 weeks from master_tasks.md.
   Move stale SOMEDAY items to `tasks/backlog.md`.

4. **Review the projects/ folder**
   Remove files for completed projects or outdated protocols.
   The projects/ folder should only contain things Claude should actively know about.

5. **Check context health**
   Open http://localhost:8000/api/context/health
   Verify all layers are within budget. Fix any that are over.

---

## When to Add a New Memory Layer

The five layers above cover 90% of use cases. You might want to add a new layer if:

- You have a recurring teaching/supervision role and want Claude to know your students'
  projects → add `memory/supervision.md` and include it in context_builder.py
- You have a grant deadline calendar Claude should always know about
  → add `memory/grants.md`
- You work across two very different research areas and need separate project spaces
  → split projects_status.md into projects_status_area1.md and projects_status_area2.md

To add a new layer:
1. Create the .md file in `memory/`
2. Open `context/context_builder.py`
3. Add a `read_memory_file()` call for the new file
4. Add the content to the `assemble_system_prompt()` function under a new labeled section
5. Add the new layer to `get_context_health()` with an appropriate token budget

---

## Summary Diagram

```
EVERY MORNING:

[long_term.md]          Layer 1: Who you are (static)
[projects_status.md]    Layer 2: Where each project stands (weekly)
[master_tasks.md]       Layer 3: What needs doing (daily)
[daily_logs/last 3d]    Layer 4: What happened recently (daily)
[Google Calendar]       Layer 5: Today's schedule (live)
[Gmail starred]         Layer 5: Urgent emails (live)
         │
         ▼
  context_builder.py
  (assembles + checks budgets)
         │
         ▼
  System Prompt (~5,000 tokens)
         │
         ├──► Skill: generate_morning_briefing() → UI left panel
         └──► Skill: generate_schedule()          → UI left panel

THROUGHOUT THE DAY:
  System Prompt (rebuilt from files on each call)
  + conversation history (in-browser sessionStorage)
         │
         ▼
  Skill: chat() → UI right panel

END OF DAY:
  Full day's chat history
         │
         ├──► Skill: generate_daily_summary()    → memory/daily_logs/today.md
         ├──► Skill: extract_project_updates()   → memory/projects_status.md (updated)
         └──► Skill: suggest_task_updates()      → tasks/master_tasks.md (updated)

NEXT MORNING: Start again from top. Context is fresh. Memory is current.
```
