# Roo Code Project Rules

This directory contains project-level rules for Roo Code AI assistant behavior. These rules are automatically loaded when creating new tasks/chats and are read first before making any decisions.

## Rules Overview

### Critical Priority Rules

1. **10-semantic-first.md** - Mandatory semantic search before any repository reasoning
2. **20-targeted-range-only.md** - Block full file reads, only allow range-based reads
3. **30-no-fabrication.md** - Zero fabrication of file paths, line numbers, or code

### High Priority Rules

4. **40-search-to-range-workflow.md** - Complete workflow template for search → range → analyze
5. **50-empty-search-handling.md** - Proper handling of empty search results

## Rule Format

Each rule file uses TOML frontmatter with the following fields:

- `id`: Unique identifier for the rule
- `title`: Human-readable title
- `scope`: Rule scope (typically "global")
- `status`: Rule status ("active", "inactive", etc.)
- `priority`: Priority level ("critical", "high", "medium", "low")

## How It Works

These rules are automatically loaded by Roo Code and enforce consistent AI behavior across all interactions within this workspace. When you create a new task or chat from Roo Code, these rules are read first to ensure the AI assistant follows the specified workflows and constraints.

## Key Principles

1. **Semantic Search First**: Always use semantic search (`codebase_search`) before any repository analysis
2. **Targeted Reads Only**: Only read specific line ranges, never full files (unless explicitly permitted)
3. **No Fabrication**: Only reference files and code that have been found through tool results
4. **Clear Workflows**: Follow the search → range → analyze pattern
5. **Handle Empty Results**: Stop and ask for guidance when searches return no results

## Migrated From

These rules were migrated from the `rules/` directory to `.roo/rules/` to ensure they are properly loaded as project-level rules by Roo Code.
