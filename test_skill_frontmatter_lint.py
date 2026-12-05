#!/usr/bin/env python3
"""Offline self-tests for skill-frontmatter-lint.py.

Every fixture under tests/fixtures/ is synthetic — written for this test
suite, never copied from a real skill.
"""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
FIXTURES = HERE / "tests" / "fixtures"
spec = importlib.util.spec_from_file_location(
    "lint", HERE / "skill-frontmatter-lint.py")
lint = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lint)

FAILURES = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILURES.append(name)


def checks_for(fixture):
    findings = lint.lint_file(FIXTURES / fixture / "SKILL.md")
    return findings, [f.check for f in findings]


def errors_only(findings):
    return [f for f in findings if f.severity == lint.ERROR]


def run_cli(*args):
    return subprocess.run(
        [sys.executable, str(HERE / "skill-frontmatter-lint.py"), *args],
        capture_output=True, text=True)


def main():
    # --- valid fixtures produce no errors -------------------------------
    f, _ = checks_for("valid-basic")
    check("valid-basic: no errors", errors_only(f) == [])
    check("valid-basic: no findings at all", f == [])

    f, _ = checks_for("valid-quoted-colon")
    check("valid-quoted-colon: no errors", errors_only(f) == [])
    check("valid-quoted-colon: no findings at all", f == [])

    # --- the Dec 2026 failure mode --------------------------------------
    f, names = checks_for("broken-unquoted-colon")
    check("unquoted-colon: flagged", "unquoted-colon" in names)
    colon = [x for x in f if x.check == "unquoted-colon"][0]
    check("unquoted-colon: reported on line 4", colon.line == 4)
    check("unquoted-colon: is an error", colon.severity == lint.ERROR)
    check("unquoted-colon: strict parser also rejects the file",
          "yaml-parse-error" in names)

    # --- structural failures --------------------------------------------
    _, names = checks_for("broken-no-frontmatter")
    check("no-frontmatter: flagged", names == ["missing-frontmatter"])

    _, names = checks_for("broken-unclosed")
    check("unclosed: flagged", names == ["unclosed-frontmatter"])

    f, names = checks_for("broken-not-mapping")
    check("not-mapping: flagged", "frontmatter-not-mapping" in names)
    check("not-mapping: is an error", errors_only(f) != [])

    f, names = checks_for("broken-tabs")
    check("tabs: flagged", "tab-indentation" in names)
    tab = [x for x in f if x.check == "tab-indentation"][0]
    check("tabs: reported on line 5", tab.line == 5)

    f, names = checks_for("broken-duplicate-key")
    check("duplicate-key: flagged", "duplicate-key" in names)
    dup = [x for x in f if x.check == "duplicate-key"][0]
    check("duplicate-key: reported on line 4", dup.line == 4)

    # --- required fields --------------------------------------------------
    f, names = checks_for("broken-missing-name")
    check("missing name: flagged", "missing-field" in names)
    msg = [x.message for x in f if x.check == "missing-field"]
    check("missing name: message names the field",
          any("'name'" in m for m in msg))

    _, names = checks_for("broken-missing-description")
    check("missing description: flagged", "missing-field" in names)

    _, names = checks_for("broken-empty-description")
    check("empty description: flagged", "empty-field" in names)

    # --- name / description sanity ---------------------------------------
    _, names = checks_for("broken-bad-name")
    check("bad name: slug format flagged", "name-format" in names)

    _, names = checks_for("broken-nonstring-name")
    check("non-string name: flagged", "non-string-value" in names)

    long_name = "---\nname: " + "a" * 65 + "\ndescription: \"" + \
        "A description that is comfortably long enough.\"\n---\n"
    names = [x.check for x in lint.lint_text(long_name,
                                             Path("SKILL.md"))]
    check("name over 64 chars: flagged", "name-too-long" in names)

    long_desc = "---\nname: some-skill\ndescription: \"" + \
        "word " * 300 + "\"\n---\n"
    f = lint.lint_text(long_desc, Path("SKILL.md"))
    names = [x.check for x in f]
    check("description over 1024 chars: warning",
          "description-too-long" in names and errors_only(f) == [])

    short_desc = "---\nname: some-skill\ndescription: \"Short.\"\n---\n"
    names = [x.check for x in lint.lint_text(short_desc,
                                             Path("SKILL.md"))]
    check("tiny description: warning", "description-too-short" in names)

    mismatch = "---\nname: other-name\ndescription: \"" + \
        "A description that is comfortably long enough.\"\n---\n"
    f = lint.lint_text(mismatch, Path("some-dir/SKILL.md"))
    names = [x.check for x in f]
    check("name/dir mismatch: warning only",
          "name-dir-mismatch" in names and errors_only(f) == [])

    # URLs contain colons but no colon-space: must NOT be flagged.
    url_desc = "---\nname: url-skill\ndescription: Fetch " + \
        "https://example.com/data and print a summary of it.\n---\n"
    names = [x.check for x in lint.lint_text(url_desc,
                                             Path("SKILL.md"))]
    check("URL in plain scalar: no unquoted-colon flag",
          "unquoted-colon" not in names)

    # --- CLI behaviour -----------------------------------------------------
    r = run_cli(str(FIXTURES / "valid-basic" / "SKILL.md"))
    check("cli: valid file exits 0", r.returncode == 0)
    check("cli: valid file prints OK", "OK" in r.stdout)

    r = run_cli(str(FIXTURES / "broken-unquoted-colon" / "SKILL.md"))
    check("cli: broken file exits 1", r.returncode == 1)
    check("cli: broken file prints FAIL", "FAIL" in r.stdout)

    r = run_cli(str(FIXTURES))
    check("cli: directory scan exits 1", r.returncode == 1)
    check("cli: directory scan covers all 13 fixtures",
          "13 file(s) checked" in r.stdout)
    check("cli: directory scan counts 11 failed",
          "11 failed" in r.stdout)

    r = run_cli("--format", "json",
                str(FIXTURES / "valid-basic" / "SKILL.md"))
    parsed = json.loads(r.stdout)
    check("cli: json output parses with summary",
          parsed["summary"] == {"checked": 1, "failed": 0})

    r = run_cli("does-not-exist/SKILL.md")
    check("cli: missing path exits 2", r.returncode == 2)

    warn_only = HERE / "tests" / "fixtures" / "valid-basic"
    r = run_cli(str(warn_only))
    check("cli: clean tree exits 0 without --strict",
          r.returncode == 0)

    print()
    if FAILURES:
        print(f"{len(FAILURES)} test(s) FAILED")
        return 1
    print("all tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
