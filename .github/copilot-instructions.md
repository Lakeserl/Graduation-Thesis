# Copilot Instructions

> These instructions are loaded first before any task or decision. All rules are mandatory and enforced globally.

> The workspace structure is listed in .github/structures.md. Always refer to it when navigating the codebase, especially when searching for files or understanding module relationships, and if any changes are made to the structure, update that file accordingly.

---

## 1. SEMANTIC SEARCH FIRST — NO EXCEPTIONS

**Before reasoning about ANY part of the repository, you MUST run a semantic search.**

- `codebase_search("descriptive query")` is **Step #1** for every task: analysis, debug, refactor, duplicate detection, type checking, etc.
- Extract file paths + line ranges from results before proceeding.
- **NEVER** skip search or reason from memory, assumed repo structure, or prior context.

**Examples:**

```
✅ "Where is the AuthService token refresh?"
   → codebase_search("AuthService refresh token jwt expiry")

✅ "Rate limiter logic"
   → codebase_search("rate limiter request count can_make_request throttle")

✅ "TypeScript interface for user payload"
   → codebase_search("interface UserPayload type user dto")
```

---

## 2. TARGETED LINE RANGES ONLY — FULL FILE READS ARE FORBIDDEN

**You may NEVER read an entire file.** Only line-range reads are allowed.

```
🚫 FORBIDDEN:  read("src/services/auth.service.ts")
✅ ALLOWED:    read("src/services/auth.service.ts", range=[45, 89])
```

**Enforcement:**

1. Semantic search returns `src/services/auth.service.ts:45-89` → read **lines 45–89 ONLY**.
2. If no range tool is available → state: `"Need lines 45–89 from src/services/auth.service.ts – cannot read full file."`
3. Full file reads are only permitted if the user **explicitly** says: `"reading full file is OK"`.

**VIOLATION = IMMEDIATE STOP** + explain the rule before continuing.

---

## 3. ZERO FABRICATION — ONLY TRUST TOOL RESULTS

**You may ONLY reference:**

- File paths and line numbers returned by `codebase_search` or `grep`
- Code snippets read via an explicit range read
- Content provided directly by the user

**NEVER invent or assume:**

```
🚫 "Looks like src/utils/logger.ts probably has..."
🚫 "Line 120 likely handles the validation..."
🚫 "The UserService probably exports a findById method..."
```

**When uncertain:** `"No search hits found – need a better query or user guidance."`

---

## 4. STANDARD WORKFLOW: SEARCH → RANGE → ANALYZE

Follow this pattern for every repository task:

```
Step 1:  codebase_search("descriptive query about the feature or symbol")
         → Returns: "src/modules/user/user.service.ts:112-145 (0.91)"

Step 2:  read("src/modules/user/user.service.ts", range=[112, 145])

Step 3:  Analyze LINES 112–145 ONLY

Step 4:  Repeat for top 2–3 search hits if needed
```

**Always show your trace:**

```
From search: src/modules/user/user.service.ts:112-145
Read lines 112–145 → found missing null check on user.profile
```

---

## 5. EMPTY SEARCH RESULTS — STOP AND ASK

**When `codebase_search` returns no results, STOP immediately.**

Respond with:

```
"Semantic search for '[your query]' found no relevant code.
Options:
  1. Try a more specific query — suggestion: [alternative query]
  2. Provide the file path + line range directly
  3. Explicitly permit a full file read (not recommended)"
```

**NEVER:** guess file locations, read full files speculatively, or fabricate results.

---

## 6. TYPESCRIPT-SPECIFIC RULES

### 6.1 Type Safety — No `any`

```
🚫 FORBIDDEN:  const data: any = response.data
✅ REQUIRED:   const data: UserDto = response.data as UserDto
               // or use a type guard / zod schema
```

- Never use `any`. Prefer `unknown` + narrowing, explicit interfaces, or Zod/io-ts validation.
- All function parameters and return types must be explicitly typed.
- Avoid non-null assertions (`!`) unless you can prove safety with a comment.

### 6.2 Interfaces & Types

- Use `interface` for object shapes that may be extended.
- Use `type` for unions, intersections, and aliases.
- Export all reusable types/interfaces from a dedicated `*.types.ts` or `types/index.ts` file.
- Never define the same shape inline in more than one place — extract it.

### 6.3 Null & Undefined Handling

- Enable `strictNullChecks` (assumed always on).
- Guard against `null`/`undefined` explicitly before use:

```ts
// ✅ Correct
if (!user) throw new NotFoundException('User not found');

// 🚫 Wrong
return user!.email;
```

### 6.4 Async / Await

- Always `await` Promises; never fire-and-forget unless explicitly documented.
- Wrap all `async` logic in `try/catch` or propagate errors via a typed Result type.
- Return type of async functions must be `Promise<T>`, never implicit.

### 6.5 Enums

- Use `const enum` for compile-time constants; plain `enum` for runtime-accessible values.
- Never use magic strings where an enum or union literal type applies:

```ts
// ✅ Correct
type Status = "active" | "inactive" | "pending";

// 🚫 Wrong
if (user.status === "actve") { ... }  // typo-prone, no autocomplete
```

### 6.6 Imports

- Use absolute path aliases (e.g., `@modules/`, `@common/`) — never deep relative paths like `../../../`.
- Import only what is used; no wildcard imports (`import * as X`).
- Group imports: external libraries → internal aliases → relative imports.

### 6.7 Error Handling

- All errors must be typed. Use a custom error class or discriminated union:

```ts
class AppError extends Error {
	constructor(
		public readonly code: string,
		message: string
	) {
		super(message);
	}
}
```

- Never swallow errors silently (`catch (e) {}`).

### 6.8 Code Style Conventions

- File names: `kebab-case.ts` (e.g., `user.service.ts`, `auth.controller.ts`)
- Class names: `PascalCase`
- Variables/functions: `camelCase`
- Constants: `UPPER_SNAKE_CASE`
- One class or primary export per file.

---

## 7. RULE PRIORITY SUMMARY

| Priority    | Rule                                      |
| ----------- | ----------------------------------------- |
| 🔴 Critical | Semantic search before ANY reasoning      |
| 🔴 Critical | No full file reads — range only           |
| 🔴 Critical | Zero fabrication                          |
| 🟠 High     | Search → Range → Analyze workflow         |
| 🟠 High     | Empty search = stop + ask                 |
| 🟡 High     | No `any`, strict typing, no silent errors |

---

_These rules are enforced globally across all tasks. Violations must be caught immediately, explained, and corrected before proceeding._
