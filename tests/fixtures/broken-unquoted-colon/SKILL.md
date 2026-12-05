---
name: broken-unquoted-colon
version: 1.0.0
description: Maintain an agent's long-term memory files: deduplicate, expire stale facts, and keep a clean index.
---

# Broken Unquoted Colon

The description above is the exact failure mode from Dec 2026: an
unquoted colon inside a plain scalar. Strict YAML parsers reject it.
