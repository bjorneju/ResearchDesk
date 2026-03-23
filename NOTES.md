# Notes & Ideas Inbox

## Inbox

### 2026-03-23 — Schedule proposal polish (deferred from EOD/history work)

Three items from the Feature 3 spec that weren't implemented:
- **Drag/reorder between proposal slots**: allow dragging a task from one slot row to another in the `schedule-proposal` panel. Currently only the visual timeline supports drag.
- **Swap button on proposal rows**: a small ⇄ button per row to swap two slots without needing to use two dropdowns.
- **Visual timeline in proposal**: replace the table-style slot rows with a fully proportional mini-timeline (like `ts-slot-timeline`) so the proposal and the left-column timeline look the same. Would make the mismatch between the two panels disappear entirely.

### 2026-03-23 — Calendar event interaction ideas

Now that calendar events are rendered on the timeline as non-interactive blocks:
- Consider adding a tooltip/click handler so clicking a calendar block shows event details (description, attendees).
- Could auto-detect calendar events that overlap with task slots and warn the user in the proposal.
- All-day events (date-only `start_time`) are currently excluded from the timeline since they have no time component — might be worth showing them in a separate "all-day" banner at the top.

## Parked
