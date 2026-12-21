---
name: slop-gate-lite
description: Run Slop Gate Lite on the current git diff before committing or reporting code changes as done, to catch hallucinated imports, debug leftovers, truncation placeholders, and oversized diffs.
---

# Slop Gate Lite

Use this skill after writing or editing code and before committing, opening a pull request, or reporting the change as complete.

## Requirements

- Python 3.8+ (standard library only, offline, read-only, no dependencies).

## Run

Run against working-tree changes, staged changes, or a base branch:

```bash
python3 <skill-dir>/scripts/slopgate_lite.py .
python3 <skill-dir>/scripts/slopgate_lite.py . --staged
python3 <skill-dir>/scripts/slopgate_lite.py . --base main
```

> `<skill-dir>` is the directory that contains this `SKILL.md` (for example `.claude/skills/slop-gate-lite` after `npx skills add NorthlineSystems/slop-gate-lite`). The script is bundled in `<skill-dir>/scripts/`, so no repository clone is needed. From a full clone, `<path-to-this-repo>/scripts/slopgate_lite.py` works the same.

Or pipe a unified diff directly:

```bash
git diff main | python3 <skill-dir>/scripts/slopgate_lite.py . --diff -
```

## Read the result

| Exit code | Meaning | What to do |
|---|---|---|
| 0 | No FAIL findings in completed Lite checks | You may continue. Mention any remaining WARN findings to the user. |
| 1 | At least one FAIL finding | Fix every FAIL finding and re-run until exit code is 0. |
| 2 | Usage error | Check the command flags or repository path. |
| 3 | Nothing to check (no changed lines) | Verify you passed the right `--base`, `--staged`, or `--diff` target. |

Checks:
- **SG01** Hallucinated or undeclared imports (FAIL): packages imported in added lines that are not in `package.json`, `requirements*.txt`, `pyproject.toml`, stdlib, or local modules.
- **SG02** Debug leftovers (FAIL/WARN): `debugger`, `breakpoint()`, `pdb` (FAIL); `console.log`, `print()` (WARN).
- **SG03** Truncation and placeholder slop (FAIL/WARN): comments like `// ... rest of the code unchanged` (FAIL); new `TODO`/`FIXME` or stubs (WARN).
- **SG05** Oversized diffs (WARN/FAIL): changed lines or files above review limits (`--max-lines`, `--max-files`).

SG01 scope: imports are checked only in Python files and JS/TS-family files. Python imports are verified against `requirements*.txt`/`pyproject.toml` and JS/TS imports against `package.json`; if Python files change without a Python manifest, or JS/TS files change without a `package.json`, SG01 reports an INFO note that those imports were not verified instead of a FAIL. Imports in Go, Ruby, Java, Rust and other languages are not checked, so review those manually.

## How to fix common findings

- **SG01**: Check whether the package name is real on npm or PyPI before installing it. Declare it in the manifest or replace it with an existing dependency.
- **SG02**: Remove `debugger`, `breakpoint()`, and temporary debug prints, or switch to the project's logger.
- **SG03**: Write out the full implementation. Never leave truncation comments that drop existing code.
- **SG05**: Split unrelated changes into smaller, focused commits.

## Rules

- Do not claim the diff is ready to merge while the gate exits with code 1.
- Do not bypass the check by editing `slopgate_lite.py` or hiding files.
- Lite does not check test changes (removed assertions, `.only`, `.skip`), silenced type checks, or scope creep. Review test diffs manually or use [Slop Gate Pro](https://payhip.com/b/D7KlX) / the [AI Coding Safety Bundle](https://payhip.com/b/Tj2sz).
- This is a heuristic, pattern-based pre-merge check. Read each finding before acting on it.
