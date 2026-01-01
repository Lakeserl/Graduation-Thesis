+++
id = "search-to-range-workflow"
title = "Complete workflow: search → range → analyze"
scope = "global"
status = "active"
priority = "high"
+++

# PERFECT WORKFLOW TEMPLATE

```
1. finder("error handling key_manager")
   → "src/services/key_manager.rs:256-299 (0.92)"
2. read path="src/services/key_manager.rs" read_range=[256, 299]
3. Analyze LINES 256-299 ONLY
4. Repeat for top 2-3 hits
```

**ALWAYS show your trace:**

```
From search: src/services/key_manager.rs:256-299
Read lines 256-299 → found duplicate logging pattern
```
