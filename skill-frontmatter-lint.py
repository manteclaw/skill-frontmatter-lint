#!/usr/bin/env python3
"""
Skill Frontmatter Lint — strict validator for SKILL.md YAML frontmatter.

Born from a real failure: on Dec 3, 2026, 39 skill updates were flagged in
review because unquoted colons inside frontmatter `description` fields
broke strict YAML parsing. The files looked fine, most lenient parsers
accepted them, and the breakage only surfaced at publish time. This lint
exists so that class of failure is caught locally, before anything ships.

It scans one SKILL.md file, or a directory tree of them, and reports per
file, with line numbers where the problem is locatable:

  * YAML parse errors (with the parser's line number)
  * missing required fields (`name`, `description`)
  * unquoted-colon risks in plain scalars (the Dec 2026 failure mode)
  * duplicate top-level keys
  * tabs in indentation
  * name / description sanity: slug format, length, string type,
    and (as a warning) name not matching the containing directory

Usage:
  python3 skill-frontmatter-lint.py SKILL.md
  python3 skill-frontmatter-lint.py path/to/skills/        # recursive
  python3 skill-frontmatter-lint.py a/SKILL.md b/SKILL.md
  python3 skill-frontmatter-lint.py --strict skills/        # warnings fail too
  python3 skill-frontmatter-lint.py --format json skills/

Exit codes: 0 = every file clean, 1 = at least one file failed,
2 = could not run (bad path, PyYAML missing).

Requires PyYAML (pip install pyyaml). Everything else is stdlib.
"""
import argparse
import json
import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - exercised only without pyyaml
    yaml = None

REQUIRED_FIELDS = ("name", "description")
NAME_MAX = 64          # skill-name length limit used by major registries
DESCRIPTION_MAX = 1024  # description length limit used by major registries
DESCRIPTION_MIN = 10   # shorter than this is almost certainly a placeholder

SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
TOP_KEY_RE = re.compile(r"^([A-Za-z0-9_-]+):(.*)$")

ERROR = "error"
WARNING = "warning"


class Finding:
    __slots__ = ("severity", "check", "line", "message")

    def __init__(self, severity, check, line, message):
        self.severity = severity
        self.check = check
        self.line = line
        self.message = message

    def to_dict(self):
        return {"severity": self.severity, "check": self.check,
                "line": self.line, "message": self.message}


def split_frontmatter(text):
    """Return (frontmatter_lines, error_finding_or_None).

    frontmatter_lines is a list of (lineno, raw_line) with 1-based line
    numbers counted from the start of the file, or None when there is no
    usable frontmatter block.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, Finding(ERROR, "missing-frontmatter", 1,
                             "file does not start with a '---' frontmatter "
                             "delimiter")
    for i in range(1, len(lines)):
        if lines[i].strip() in ("---", "..."):
            return [(n + 1, lines[n]) for n in range(1, i)], None
    return None, Finding(ERROR, "unclosed-frontmatter", 1,
                         "frontmatter block is never closed with '---'")


def check_tabs(fm_lines):
    findings = []
    for lineno, raw in fm_lines:
        stripped = raw.lstrip(" \t")
        indent = raw[:len(raw) - len(stripped)]
        if "\t" in indent:
            findings.append(Finding(
                ERROR, "tab-indentation", lineno,
                "tab character in indentation (YAML forbids tabs for "
                "indentation)"))
    return findings


def check_duplicate_keys(fm_lines):
    findings = []
    seen = {}
    for lineno, raw in fm_lines:
        if raw[:1] in (" ", "\t", "#", "-"):
            continue  # only top-level keys (column 0, not a list item)
        m = TOP_KEY_RE.match(raw)
        if not m:
            continue
        key = m.group(1)
        if key in seen:
            findings.append(Finding(
                ERROR, "duplicate-key", lineno,
                f"duplicate top-level key '{key}' (first defined on line "
                f"{seen[key]}); most parsers silently keep only one value"))
        else:
            seen[key] = lineno
    return findings


def check_unquoted_colons(fm_lines):
    """Flag plain (unquoted) scalar values containing ': ' or ending ':'.

    This is the exact shape that broke strict parsing in Dec 2026:
        description: Maintain memory files: deduplicate and expire facts
    A strict parser reads the second colon as a nested mapping start and
    errors out. Quoted scalars, URLs (colon with no following space),
    block scalars (| and >) and flow collections are all fine.
    """
    findings = []
    for lineno, raw in fm_lines:
        if raw[:1] in (" ", "\t"):
            continue  # heuristic covers top-level keys only
        m = TOP_KEY_RE.match(raw)
        if not m:
            continue
        value = m.group(2).strip()
        if not value:
            continue
        if value[0] in ("\"", "'", "|", ">", "[", "{"):
            continue  # quoted, block scalar, or flow collection
        # Strip a trailing comment before judging the scalar itself.
        scalar = value.split(" #", 1)[0].rstrip()
        if ": " in scalar or scalar.endswith(":"):
            findings.append(Finding(
                ERROR, "unquoted-colon", lineno,
                "plain scalar contains an unquoted colon followed by a "
                "space (or ends with a colon); strict YAML parsers reject "
                "this — wrap the value in double quotes"))
    return findings


def key_line(fm_lines, key):
    for lineno, raw in fm_lines:
        m = TOP_KEY_RE.match(raw)
        if m and m.group(1) == key:
            return lineno
    return None


def check_semantics(data, fm_lines, path):
    """Validate the parsed frontmatter mapping."""
    findings = []
    if not isinstance(data, dict):
        findings.append(Finding(
            ERROR, "frontmatter-not-mapping", 1,
            "frontmatter did not parse to a mapping of fields"))
        return findings

    for field in REQUIRED_FIELDS:
        if field not in data:
            findings.append(Finding(
                ERROR, "missing-field", None,
                f"required field '{field}' is missing"))
        elif data[field] is None or (isinstance(data[field], str)
                                     and not data[field].strip()):
            findings.append(Finding(
                ERROR, "empty-field", key_line(fm_lines, field),
                f"required field '{field}' is present but empty"))

    name = data.get("name")
    if isinstance(name, str) and name.strip():
        line = key_line(fm_lines, "name")
        if not SLUG_RE.match(name):
            findings.append(Finding(
                ERROR, "name-format", line,
                f"name '{name}' is not a valid slug (lowercase letters, "
                "digits and single hyphens only)"))
        if len(name) > NAME_MAX:
            findings.append(Finding(
                ERROR, "name-too-long", line,
                f"name is {len(name)} characters; the limit is {NAME_MAX}"))
        if path.name == "SKILL.md":
            dirname = path.parent.name
            if dirname and dirname != name:
                findings.append(Finding(
                    WARNING, "name-dir-mismatch", line,
                    f"name '{name}' does not match its directory "
                    f"'{dirname}' (several registries require them to "
                    "match)"))
    elif name is not None and not isinstance(name, str):
        findings.append(Finding(
            ERROR, "non-string-value", key_line(fm_lines, "name"),
            f"name parsed as {type(name).__name__}, not a string"))

    desc = data.get("description")
    if isinstance(desc, str) and desc.strip():
        line = key_line(fm_lines, "description")
        if len(desc) > DESCRIPTION_MAX:
            findings.append(Finding(
                WARNING, "description-too-long", line,
                f"description is {len(desc)} characters; the limit is "
                f"{DESCRIPTION_MAX}"))
        if len(desc.strip()) < DESCRIPTION_MIN:
            findings.append(Finding(
                WARNING, "description-too-short", line,
                "description is under "
                f"{DESCRIPTION_MIN} characters — too short to tell a "
                "reader (or an agent) when to use this skill"))
    elif desc is not None and not isinstance(desc, str):
        findings.append(Finding(
            ERROR, "non-string-value", key_line(fm_lines, "description"),
            f"description parsed as {type(desc).__name__}, not a string"))
    return findings


def lint_text(text, path):
    """Lint one SKILL.md's contents. Returns a list of Findings."""
    fm_lines, err = split_frontmatter(text)
    if err is not None:
        return [err]
    findings = []
    findings += check_tabs(fm_lines)
    findings += check_duplicate_keys(fm_lines)
    findings += check_unquoted_colons(fm_lines)

    raw_block = "\n".join(raw for _, raw in fm_lines)
    try:
        data = yaml.safe_load(raw_block) if raw_block.strip() else {}
    except yaml.YAMLError as exc:
        line = None
        mark = getattr(exc, "problem_mark", None)
        if mark is not None:
            line = mark.line + 2  # 0-based in block -> 1-based in file
        problem = getattr(exc, "problem", None) or str(exc).splitlines()[0]
        findings.append(Finding(ERROR, "yaml-parse-error", line,
                                f"YAML parse error: {problem}"))
        return findings
    if data is None:
        data = {}
    findings += check_semantics(data, fm_lines, path)
    return findings


def lint_file(path):
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [Finding(ERROR, "unreadable-file", None,
                        f"could not read file: {exc}")]
    return lint_text(text, path)


def collect_files(paths):
    """Expand CLI paths into a sorted list of files to lint."""
    files = []
    bad = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            files += sorted(p.rglob("SKILL.md"))
        elif p.is_file():
            files.append(p)
        else:
            bad.append(raw)
    return files, bad


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Strict validator for SKILL.md YAML frontmatter.")
    ap.add_argument("paths", nargs="+",
                    help="SKILL.md files and/or directories to scan "
                         "(directories are searched recursively)")
    ap.add_argument("--strict", action="store_true",
                    help="treat warnings as failures too")
    ap.add_argument("--format", choices=("text", "json"), default="text",
                    help="output format (default: text)")
    args = ap.parse_args(argv)

    if yaml is None:
        print("error: PyYAML is required (pip install pyyaml)",
              file=sys.stderr)
        return 2

    files, bad = collect_files(args.paths)
    for raw in bad:
        print(f"error: no such file or directory: {raw}", file=sys.stderr)
    if bad:
        return 2
    if not files:
        print("error: no SKILL.md files found under the given paths",
              file=sys.stderr)
        return 2

    results = []
    failed_files = 0
    for path in files:
        findings = lint_file(path)
        errors = [f for f in findings if f.severity == ERROR]
        warnings = [f for f in findings if f.severity == WARNING]
        failed = bool(errors) or (args.strict and bool(warnings))
        if failed:
            failed_files += 1
        results.append({"file": str(path), "ok": not failed,
                        "findings": [f.to_dict() for f in findings]})

    if args.format == "json":
        print(json.dumps({"files": results,
                          "summary": {"checked": len(results),
                                      "failed": failed_files}}, indent=2))
    else:
        for r in results:
            if r["ok"] and not r["findings"]:
                print(f"OK   {r['file']}")
                continue
            status = "FAIL" if not r["ok"] else "OK  "
            print(f"{status} {r['file']}")
            for f in r["findings"]:
                loc = f"line {f['line']}: " if f["line"] else ""
                print(f"  [{f['severity']}] {loc}{f['check']}: "
                      f"{f['message']}")
        print(f"\n{len(results)} file(s) checked, {failed_files} failed")
    return 1 if failed_files else 0


if __name__ == "__main__":
    sys.exit(main())
