+++
id = "semantic-first"
title = "MANDATORY: Semantic search BEFORE any repo reasoning"
scope = "global"
status = "active"
priority = "critical"
+++

# SEMANTIC SEARCH IS STEP #1 - ALWAYS

**For ANY repo task (analysis, debug, refactor, duplicate detection):**

1. **FIRST**: `finder("descriptive query")`
2. **THEN**: Extract file paths + line ranges from results
3. **NEVER**: Skip search or reason from memory/repo structure

**Examples:**

```
✅ "key_manager_get_key benchmark" → finder("key_manager_get_key divan bench")
✅ "rate limiter patterns" → finder("rate limiter get_request_count can_make_request")
```
