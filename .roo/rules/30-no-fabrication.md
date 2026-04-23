+++
id = "no-fabrication"
title = "ZERO fabrication of file paths/lines/code"
scope = "global"
status = "active"
priority = "critical"
+++

# ONLY TRUST TOOL RESULTS

**You can ONLY mention:**

- File paths/lines from `finder` or `Grep` results
- User-provided content

**NEVER invent:**

- "Looks like src/handlers.rs has..."
- Line numbers you didn't see in search
- Code snippets you didn't read via range

**When uncertain:** "No search hits - need better query or user guidance"
