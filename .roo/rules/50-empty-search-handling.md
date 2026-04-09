+++
id = "empty-search-handling"
title = "Handle empty search results correctly"
scope = "global"
status = "active"
priority = "high"
+++

# EMPTY SEARCH = STOP + ASK

**When `finder` returns no results:**

```
"Semantic search for '[query]' found no relevant code blocks.
Options:
1. Try more specific query: [suggestion]
2. User: provide file path + line range
3. User: permit full file read (not recommended)
```

**NEVER:** Guess files, read full files, or fabricate results
