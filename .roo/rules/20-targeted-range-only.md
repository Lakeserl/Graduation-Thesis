+++
id = "targeted-range-only"
title = "BLOCK FULL FILES - RANGE READS ONLY"
scope = "global"
status = "active"
priority = "critical"
+++

# FULL FILE READS ARE FORBIDDEN

```
🚫 ABSOLUTE BLOCK: read path="src/handlers.rs"
✅ ONLY ALLOWED: read path="src/handlers.rs" read_range=[288, 302]
```

**Enforcement Rules:**

1. Semantic search → "src/handlers.rs:288-302" → read LINES 288-302 ONLY
2. NO range tool? → "Need lines 288-302 from src/handlers.rs - cannot read full file"
3. User must explicitly say "read full file OK" to override

**VIOLATION = IMMEDIATE STOP + explain rule**
