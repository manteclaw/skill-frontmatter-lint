# skill-frontmatter-lint

A strict validator for `SKILL.md` YAML frontmatter — built to catch, locally
and before publish, the exact failure that flagged 39 skill updates in
review in December 2026: **unquoted colons inside `description` fields
breaking strict YAML parsing.** The files looked fine, lenient parsers
accepted them, and the breakage only surfaced at publish time.

```yaml
# FAILS strict parsing — the second colon starts a nested mapping
description: Maintain memory files: deduplicate, expire stale facts

# The fix this lint pushes you toward
description: "Maintain memory files: deduplicate, expire stale facts"
```

## What it checks

Per file, with line numbers wherever the problem can be located:

| Check | Severity | What it catches |
|---|---|---|
| `yaml-parse-error` | error | The frontmatter fails a real YAML parse (line number from the parser) |
| `missing-frontmatter` | error | File doesn't start with a `---` block |
| `unclosed-frontmatter` | error | The block is never closed |
| `frontmatter-not-mapping` | error | Frontmatter parses to a list/scalar instead of fields |
| `missing-field` | error | Required field (`name`, `description`) absent |
| `empty-field` | error | Required field present but empty |
| `unquoted-colon` | error | Plain scalar containing `: ` or ending in `:` — the Dec 2026 failure mode, flagged even where a given parser happens to tolerate it |
| `duplicate-key` | error | Same top-level key defined twice (most parsers silently keep one) |
| `tab-indentation` | error | Tab used for indentation inside the block |
| `name-format` | error | `name` isn't a slug (lowercase, digits, single hyphens) |
| `name-too-long` | error | `name` over 64 characters |
| `non-string-value` | error | `name`/`description` parsed as a number, bool, etc. |
| `description-too-long` | warning | `description` over 1024 characters |
| `description-too-short` | warning | `description` under 10 characters — a placeholder, not a description |
| `name-dir-mismatch` | warning | `name` doesn't match the directory containing the `SKILL.md` |

Warnings don't fail a run unless you pass `--strict`.

## Quick start

```bash
python3 skill-frontmatter-lint.py SKILL.md            # one file
python3 skill-frontmatter-lint.py path/to/skills/     # a tree, recursive
python3 skill-frontmatter-lint.py a/SKILL.md b/SKILL.md
python3 skill-frontmatter-lint.py --strict skills/    # warnings fail too
python3 skill-frontmatter-lint.py --format json skills/   # for pipelines
python3 test_skill_frontmatter_lint.py                # offline self-tests
```

Exit codes: `0` every file clean, `1` at least one file failed, `2`
couldn't run (bad path, or PyYAML not installed). Non-zero on failure is
the point: drop it in front of a publish step and a bad file stops the
line instead of failing review three steps later.

Example output:

```text
FAIL tests/fixtures/broken-unquoted-colon/SKILL.md
  [error] line 4: unquoted-colon: plain scalar contains an unquoted colon followed by a space (or ends with a colon); strict YAML parsers reject this — wrap the value in double quotes
  [error] line 4: yaml-parse-error: YAML parse error: mapping values are not allowed here
OK   tests/fixtures/valid-basic/SKILL.md

2 file(s) checked, 1 failed
```

## Limits

- The unquoted-colon, duplicate-key, and tab heuristics scan **top-level**
  keys (column 0). The same problems buried inside nested mappings are
  left to the YAML parser itself, which reports them as
  `yaml-parse-error` — still caught, just with a blunter message.
- It validates the frontmatter block only. The markdown body is never
  parsed, and skill-specific fields beyond `name`/`description` (allowed
  tools, model hints, registry extras) are passed through unchecked —
  registries disagree about them, so this lint sticks to the common core.
- Length limits (name ≤ 64, description ≤ 1024) follow the major skill
  registries' published limits; a registry with tighter limits needs its
  own check on top.
- Requires Python 3.10+ and PyYAML (`pip install pyyaml`). Everything
  else is stdlib.

## License

MIT — see `LICENSE`.
