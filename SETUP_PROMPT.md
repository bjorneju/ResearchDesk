# Project Plans System — Setup Prompt

Run this prompt once in Claude Code to scaffold the plans management system.
It is safe to run on an existing project — it checks before creating anything
and will adapt to whatever is already there.

---

```
Please set up a plans management system in this project. This may be an existing
project with files already present. Follow these rules for every step:
- Check if each file or folder already exists before creating it
- Never overwrite existing files — only create what is missing
- If something partially exists, add only the missing pieces
- Tell me what you found, what you created, and what you left alone

Work through the following:

1. SCAN THE PROJECT FIRST
   - List the top-level folder structure
   - Note whether these exist: NOTES.md, CLAUDE.md, README.md,
     /plans, .claude/commands/, and any file tree snapshot
     (e.g. file-tree.md, .filetree, tree.md)
   - Give me a brief summary of what you found before proceeding

2. /plans FOLDER
   If /plans does not exist, create it.
   For each of the following files, create only if missing:

   a) /plans/_index.md — master list with:
      - Status legend: 💡 Idea | 🌀 Brainstorming | 🟡 Planned | 🔵 In Progress | 🔁 Revisit/Refactor | ✅ Done
      - Table with columns: File | Title | Status | Priority | Updated
      - Two sections: Active and Completed

   b) /plans/_template.md — blank plan template:

      ---
      title:
      status: idea
      priority: medium
      created: YYYY-MM-DD
      updated: YYYY-MM-DD
      related-files: []
      ---

      ## Summary
      ## Full Description
      ## Activation Prompt
      ## Claude's Plan Output
      ## Execution Log
      ## Outcome / Notes

   c) /plans/_prompts.md — full reference text of all three session prompts
      (startup, wrap, workon) copied from the prompts reference if available

3. NOTES.md
   If NOTES.md does not exist, create it with:

      # Notes & Ideas Inbox
      ## Inbox
      ## Parked

   If it already exists, leave it completely alone.

4. .claude/commands/ FOLDER
   If .claude/ or .claude/commands/ do not exist, create them.
   For each command file, create only if missing:
   - .claude/commands/startup.md
   - .claude/commands/wrap.md
   - .claude/commands/workon.md
   Use the exact prompt text from the prompts reference document.
   If a command file already exists, leave it alone and tell me.

5. CLAUDE.md
   If CLAUDE.md exists, check whether it already has a Session Workflow section.
   If not, append this to the end:

      ## Session Workflow
      - Run /startup at the beginning of every session
      - Run /wrap at the end of every session
      - Run /workon to pick up or develop any idea or plan

      ## Plans Structure
      All plans live in /plans. _index.md is the master list.
      New ideas go into NOTES.md first, then graduate to /plans via /workon.

   If CLAUDE.md does not exist, create it with just the above content.
   If the section already exists, leave it alone.

6. FILE TREE SNAPSHOT
   If a file tree snapshot exists (file-tree.md, .filetree, tree.md, or similar),
   update it to include the new /plans and .claude/commands structure.
   If none exists, do not create one.

When done, give me a clear summary in three parts:
- What already existed and was left alone
- What was created
- Anything that needs my attention or a decision from me

Do not modify any source code files. Documentation only.
```
