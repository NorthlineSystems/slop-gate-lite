![Your AI says DONE. Slop Gate says BLOCK.](assets/banner.png)

# Slop Gate Lite: catch hallucinated imports and AI slop in your git diff

**Free, offline pre-merge check for code written by Claude Code, Cursor, Codex and other AI coding agents.** One Python file, standard library only, read-only. It reads your git diff and blocks the four most common kinds of AI slop before they reach main.

[![tests](https://github.com/NorthlineSystems/slop-gate-lite/actions/workflows/tests.yml/badge.svg)](https://github.com/NorthlineSystems/slop-gate-lite/actions/workflows/tests.yml) ![Python 3.8+](https://img.shields.io/badge/Python-3.8%2B-1F5BFF.svg) ![License: Free Sampler](https://img.shields.io/badge/License-Free%20Sampler-1F5BFF.svg) ![Dependencies: none](https://img.shields.io/badge/dependencies-none-1F5BFF.svg) ![Network: none](https://img.shields.io/badge/network-none-1F5BFF.svg)

## Install as an Agent Skill (Claude Code, Cursor, Codex)

```bash
npx skills add NorthlineSystems/slop-gate-lite
```

## Use as a GitHub Action

Add this workflow to `.github/workflows/slop-gate.yml` to check pull requests automatically on `ubuntu-latest` with zero external dependencies:

```yaml
name: Slop Gate Lite
on: [pull_request]

jobs:
  slop-gate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - uses: NorthlineSystems/slop-gate-lite@v1.1.0
```

Optional inputs: `base`, `repo`, `diff-file`, `max-lines` (default `400`), `max-files` (default `15`), `no-pro-hint`. Outputs: `verdict` (`PASS`, `FAIL`, `SKIPPED`, `ERROR`) and `exit-code`.

## What it checks

| ID | Finds | Level |
|---|---|---|
| SG01 | **Hallucinated / undeclared imports**: packages that are not in package.json, requirements.txt or pyproject (slopsquatting risk) | FAIL |
| SG02 | **Debug leftovers**: `debugger`, `breakpoint()`, `pdb` (FAIL), `console.log`, `print()` (WARN) | FAIL / WARN |
| SG03 | **Truncation slop**: `// ... rest of the code unchanged` (the agent silently deleted your code), new TODOs, stubs | FAIL / WARN |
| SG05 | **Oversized diffs**: more changed lines or files than a human can review | WARN / FAIL |

Exit codes: 0 = no FAIL findings, 1 = at least one FAIL, 2 = usage error, 3 = nothing to check (no changed lines). Exit code 1 on FAIL lets it work as a pre-commit hook or a CI step.

The summary never gives a merge approval. When nothing is found it says "No findings in N completed Lite checks" and lists skipped checks, and it always notes that Lite does not check test changes.

## Short example

A change adds an import that is not declared in `package.json`:

```diff
+const dayjs = require('dayjs');
```

```text
$ python3 scripts/slopgate_lite.py . --diff change.diff
Result: 1 problem to fix in 4 completed Lite checks.
Counts: checks PASS 3 · WARN 0 · FAIL 1 · SKIPPED 0 · not in Lite 8   findings: FAIL 1 · WARN 0 · INFO 0   files: 1   +6 / -0 lines

[FAIL] SG01 Hallucinated / undeclared imports - 1 finding(s)
    FAIL src/server.js:2  Package 'dayjs' is imported but not declared in any package.json
```

An undeclared import is not proof that a package was invented. It can also be a missing install step. Check the name on the registry before you install it.

**What Lite does not check:** test changes (removed assertions, `.only`, `.skip`), files outside the task, silenced type checks and the other Pro checks listed below. On a diff whose only problem is a removed assertion, Lite reports "No findings" and notes that test changes were not checked. Read test changes yourself, or use Pro.

## Quick start (30 seconds)

```bash
git clone https://github.com/NorthlineSystems/slop-gate-lite.git
cd your-project
python3 /path/to/slop-gate-lite/scripts/slopgate_lite.py .            # working tree vs HEAD
python3 /path/to/slop-gate-lite/scripts/slopgate_lite.py . --staged   # staged changes only
python3 /path/to/slop-gate-lite/scripts/slopgate_lite.py . --base main
git diff main | python3 /path/to/slop-gate-lite/scripts/slopgate_lite.py . --diff -
```

No install, no dependencies, no account. Tell your agent: *"Before every commit, run slopgate_lite.py on the staged changes and fix every FAIL."*

**Pre-commit hook:**
```bash
printf '#!/bin/sh\npython3 /path/to/slop-gate-lite/scripts/slopgate_lite.py . --staged\n' > .git/hooks/pre-commit && chmod +x .git/hooks/pre-commit
```

## Example output (bundled demo)

`python3 scripts/slopgate_lite.py demo/repo --diff demo/demo.diff`

```text
Slop Gate Lite 1.0.1 - diff file demo.diff
Result: 4 problems to fix and 2 warnings in 4 completed Lite checks.
Counts: checks PASS 1 · WARN 0 · FAIL 3 · SKIPPED 0 · not in Lite 8   findings: FAIL 4 · WARN 2 · INFO 0   files: 4   +23 / -13 lines

[FAIL] SG01 Hallucinated / undeclared imports - 2 finding(s)
    FAIL scripts/report.py:3  Import 'pandas' is not in the stdlib, not a local module and not declared in any Python manifest
         > import pandas as pd
    FAIL src/billing/invoice.ts:3  Package 'stripe-money-helpers' is imported but not declared in any package.json
         > import { roundHalfEven } from "stripe-money-helpers";
    fix: Install and declare the package (package.json / requirements) or replace it with a real one. Verify the name on the registry before installing - AI models invent package names (slopsquatting).
[FAIL] SG02 Debug leftovers - 2 finding(s)
    FAIL scripts/report.py:7  Debugger breakpoint left in code
         > breakpoint()
    WARN src/billing/invoice.ts:6  console debug output
         > console.log("items", items);
    fix: Remove the debug statement or replace it with the project's logger.
[FAIL] SG03 Placeholder & truncation slop - 2 finding(s)
    FAIL src/billing/invoice.ts:10  Truncation comment - the AI replaced real code with a placeholder
         > // ... rest of the code unchanged
    WARN src/billing/invoice.ts:13  New TODO/FIXME
         > // TODO: handle currencies
    fix: Ask the agent for the complete code. Never merge comments like '... rest of the code' - they silently delete the original code.
[PASS] SG05 Diff size

Notes:
  - Test changes were not checked (src/billing/invoice.test.ts). Lite has no test-sabotage check: removed assertions, .only and always-true assertions are SG12 in Slop Gate Pro.
  - This is not a merge approval. 8 checks of Slop Gate Pro did not run: SG04, SG06, SG07, SG08, SG09, SG10, SG11, SG12.

Not checked by Lite (Slop Gate Pro): SG04, SG06, SG07, SG08, SG09, SG10, SG11, SG12
Pro checks: SG04, SG06-SG12 (see Lite vs Pro below)
```

The same demo diff also contains scope creep, an `as any`, an empty `catch {}`, commented-out code, an unused function, a `.only` and a tautological test. Lite does not look for those. Pro does.

## Lite vs Pro

| | Lite (this repo, free) | Slop Gate Pro |
|---|:---:|:---:|
| SG01 hallucinated imports, SG02 debug leftovers, SG03 truncation slop, SG05 diff size | ✅ | ✅ |
| SG04 scope guard: block files outside the task (`--scope`, `--forbid`) | | ✅ |
| SG06 code changed without a test change | | ✅ |
| SG07 silenced checks: `@ts-ignore`, `as any`, `noqa`, strict mode switched off | | ✅ |
| SG08 swallowed errors: empty `catch {}`, `except: pass` | | ✅ |
| SG09 commented-out code, SG10 unused new functions | | ✅ |
| SG11 risky files: `.env`, lockfile without manifest, CI, migrations, deletions | | ✅ |
| SG12 test sabotage: deleted tests, `.only`, `expect(true).toBe(true)`, removed assertions | | ✅ |
| Markdown report for PR comments, JSON output, `--strict` mode | | ✅ |
| `.slopgate.json` project config (scope, ignore, limits, disabled checks) | | ✅ |
| Ready-made pre-commit hook, GitHub Action, agent skill (Claude Code, Codex, Cursor) | | ✅ |

- **Browser demo (local, no upload):** [Try the 4 Lite checks in your browser](https://northlinesystems.pages.dev/slop-gate-demo)
- **Single tool:** [Slop Gate Pro (€15 on Payhip)](https://payhip.com/b/D7KlX) · [Product page](https://northlinesystems.pages.dev/slop-gate?utm_source=github&utm_medium=readme&utm_campaign=slop-gate-lite)
- **All 6 tools:** [AI Coding Safety Bundle (€49 on Payhip)](https://payhip.com/b/Tj2sz)

## How it works

Slop Gate Lite parses the unified diff (from git or a file), reads your manifests (package.json, requirements*.txt, pyproject.toml, Pipfile, setup.cfg) and checks only the **added** lines. It knows the Python standard library, Node built-ins, local modules and tsconfig path aliases, so `import os` or `@/lib/money` do not trigger SG01.

It is a heuristic, pattern-based check. It can miss things and it can flag something that is fine. Read the findings before you act on them.

## Support

Questions, bug reports or a false positive? Open an issue in this repository, or email northlinesystems@proton.me with the command you ran, the output (secrets masked) and your Python version. Please do not paste private code or credentials into a public issue.

**Primary link: [Slop Gate Pro: all 12 checks, demo and purchase](https://northlinesystems.pages.dev/slop-gate?utm_source=github&utm_medium=readme&utm_campaign=slop-gate-lite)**

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## License

Free to use, modify and share (Northline Systems Free Sampler License v1.0, see [LICENSE](LICENSE)); not for resale. Slop Gate Pro is a separate, paid product by Northline Systems. Questions: northlinesystems@proton.me
