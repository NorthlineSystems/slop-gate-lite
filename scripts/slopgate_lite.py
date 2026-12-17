#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Slop Gate Lite - free pre-merge check for AI-written diffs.

Northline Systems · Free Sampler License · https://payhip.com/b/D7KlX (Pro version)
Python 3.8+ standard library only. Offline and read-only: it never edits,
stages, commits, installs or uploads anything. Same input -> same report.

Lite checks: SG01 hallucinated imports, SG02 debug leftovers,
SG03 placeholder / truncation slop, SG05 diff size.

Usage:
  python3 slopgate_lite.py [REPO] [--diff FILE|-] [--base REF] [--staged]
                           [--max-lines N] [--max-files N]
Exit codes: 0 = no FAIL findings, 1 = at least one FAIL, 2 = usage error,
3 = nothing to check (no changed lines in the diff).

The summary never gives a merge approval. When no check reports a finding it
says "No findings in N completed Lite checks" and lists skipped checks.
"""
import argparse
import json
import os
import re
import subprocess
import sys

VERSION = "1.0.1"
TOOL = "Slop Gate Lite"

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "env", "__pycache__", "dist", "build", ".next", ".nuxt",
             ".svelte-kit", "coverage", ".turbo", ".cache", "target", "vendor", ".idea", ".vscode", "out",
             ".mypy_cache", ".pytest_cache", ".tox"}
PY_EXT = {".py"}
JS_EXT = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".vue", ".svelte"}
CODE_EXT = PY_EXT | JS_EXT | {".go", ".rb", ".java", ".kt", ".rs", ".php", ".cs", ".swift"}
LOCKFILES = {"package-lock.json": "package.json", "yarn.lock": "package.json", "pnpm-lock.yaml": "package.json",
             "bun.lockb": "package.json", "bun.lock": "package.json", "poetry.lock": "pyproject.toml",
             "uv.lock": "pyproject.toml", "Pipfile.lock": "Pipfile", "Cargo.lock": "Cargo.toml",
             "composer.lock": "composer.json", "Gemfile.lock": "Gemfile"}
GENERATED_RE = re.compile(r"(\.min\.(js|css)$|\.snap$|\.map$|(^|/)(dist|build|out|\.next|coverage)/)")
TEST_RE = re.compile(r"((^|/)(tests?|__tests__|spec|specs|e2e)/|(^|/)test_[^/]*\.py$|_test\.(py|go)$|(^|/)conftest\.py$"
                     r"|\.(test|spec)\.(js|jsx|ts|tsx|mjs|cjs)$)")

CHECKS = [
    ("SG01", "Hallucinated / undeclared imports"),
    ("SG02", "Debug leftovers"),
    ("SG03", "Placeholder & truncation slop"),
    ("SG05", "Diff size"),
]
FIX = {
    "SG01": "Install and declare the package (package.json / requirements) or replace it with a real one. Verify the name on the registry before installing - AI models invent package names (slopsquatting).",
    "SG02": "Remove the debug statement or replace it with the project's logger.",
    "SG03": "Ask the agent for the complete code. Never merge comments like '... rest of the code' - they silently delete the original code.",
    "SG05": "Split the change into smaller commits/PRs that can be reviewed.",
}

DEFAULT_CFG = {"allow_print": ["scripts/**", "bin/**", "cli/**", "**/cli.py", "**/__main__.py", "**/manage.py"],
               "max_changed_lines": 400, "max_files": 15}

STDLIB_FALLBACK = {"abc", "argparse", "array", "ast", "asyncio", "base64", "bisect", "builtins", "calendar", "cmath",
    "collections", "concurrent", "configparser", "contextlib", "copy", "csv", "ctypes", "dataclasses", "datetime",
    "decimal", "difflib", "email", "enum", "errno", "fnmatch", "fractions", "functools", "gc", "getpass", "gettext",
    "glob", "gzip", "hashlib", "heapq", "hmac", "html", "http", "imaplib", "importlib", "inspect", "io", "ipaddress",
    "itertools", "json", "logging", "lzma", "math", "mimetypes", "multiprocessing", "numbers", "operator", "os",
    "pathlib", "pickle", "platform", "pprint", "queue", "random", "re", "secrets", "select", "shlex", "shutil",
    "signal", "smtplib", "socket", "sqlite3", "ssl", "stat", "statistics", "string", "struct", "subprocess", "sys",
    "tempfile", "textwrap", "threading", "time", "timeit", "tkinter", "traceback", "types", "typing", "unicodedata",
    "unittest", "urllib", "uuid", "warnings", "weakref", "xml", "zipfile", "zlib", "zoneinfo", "pdb", "site",
    "tomllib", "venv", "wsgiref", "xmlrpc", "selectors", "codecs", "locale", "binascii", "atexit", "cProfile",
    "profile", "pstats", "trace", "doctest", "graphlib", "contextvars", "sched", "tarfile", "bz2", "filecmp"}
STDLIB = set(getattr(sys, "stdlib_module_names", ())) | STDLIB_FALLBACK | {"__future__"}

PY_ALIASES = {"PIL": ["pillow"], "yaml": ["pyyaml"], "cv2": ["opencv-python", "opencv-python-headless", "opencv-contrib-python"],
    "sklearn": ["scikit-learn"], "skimage": ["scikit-image"], "bs4": ["beautifulsoup4"], "dotenv": ["python-dotenv"],
    "jwt": ["pyjwt"], "dateutil": ["python-dateutil"], "attr": ["attrs"], "Crypto": ["pycryptodome", "pycryptodomex"],
    "magic": ["python-magic"], "docx": ["python-docx"], "pptx": ["python-pptx"], "serial": ["pyserial"],
    "OpenSSL": ["pyopenssl"], "git": ["gitpython"], "telegram": ["python-telegram-bot"], "fitz": ["pymupdf"],
    "slugify": ["python-slugify"], "multipart": ["python-multipart"], "jose": ["python-jose"],
    "psycopg2": ["psycopg2-binary", "psycopg2"], "MySQLdb": ["mysqlclient"], "zmq": ["pyzmq"], "usb": ["pyusb"],
    "websocket": ["websocket-client"], "kafka": ["kafka-python"], "pkg_resources": ["setuptools"],
    "google": ["protobuf", "google-api-python-client", "google-cloud-storage", "google-generativeai", "google-genai"],
    "dns": ["dnspython"], "nacl": ["pynacl"], "github": ["pygithub"], "markdown": ["markdown"], "win32api": ["pywin32"],
    "Levenshtein": ["python-levenshtein", "levenshtein"], "socks": ["pysocks"], "googleapiclient": ["google-api-python-client"],
    "dotenv_values": ["python-dotenv"], "mpl_toolkits": ["matplotlib"], "typing_extensions": ["typing-extensions"]}

NODE_BUILTINS = {"assert", "async_hooks", "buffer", "child_process", "cluster", "console", "constants", "crypto",
    "dgram", "diagnostics_channel", "dns", "domain", "events", "fs", "http", "http2", "https", "inspector", "module",
    "net", "os", "path", "perf_hooks", "process", "punycode", "querystring", "readline", "repl", "stream",
    "string_decoder", "sys", "timers", "tls", "trace_events", "tty", "url", "util", "v8", "vm", "wasi",
    "worker_threads", "zlib", "test"}

JS_IMPORT_RES = [re.compile(r) for r in (
    r"""^\s*import\s+(?:type\s+)?(?:[\w*{}\s,$]+\s+from\s+)?['"]([^'"]+)['"]""",
    r"""^\s*export\s+(?:type\s+)?[\w*{}\s,$]+\s+from\s+['"]([^'"]+)['"]""",
    r"""^\s*\}\s*from\s+['"]([^'"]+)['"]""",
    r"""\brequire\(\s*['"]([^'"]+)['"]\s*\)""",
    r"""\bimport\(\s*['"]([^'"]+)['"]\s*\)""")]
PY_IMPORT_RE = re.compile(r"^\s*import\s+([\w\.]+(?:\s+as\s+\w+)?(?:\s*,\s*[\w\.]+(?:\s+as\s+\w+)?)*)\s*(#.*)?$")
PY_FROM_RE = re.compile(r"^\s*from\s+([\w\.]+)\s+import\b")

TRUNC_RE = re.compile(r"(rest of (the )?(code|file|implementation|function|component|class|logic)|existing code"
                      r"( (here|remains|unchanged|goes here|stays))?\b|\.\.\.\s*(existing|rest|other|remaining|previous)\b"
                      r"|(code|logic|implementation) (remains|stays) (the same|unchanged)|unchanged (code|lines)"
                      r"|keep (the )?existing (code|logic)|same as (before|above)\s*\.{0,3}\s*$)", re.I)
TODO_RE = re.compile(r"\b(TODO|FIXME|XXX|HACK)\b")
STUB_RE = re.compile(r"(raise\s+NotImplementedError|throw\s+new\s+Error\(\s*['\"\x60](not\s+implemented|todo|implement)"
                     r"|\bpass\s*#\s*(todo|implement)|\blorem ipsum\b|\b(mock|dummy|fake|hard-?coded|placeholder) "
                     r"(data|response|value|implementation)s?\b.*\b(for now|until|temporar)"
                     r"|\b(for now|temporarily)\b.*\b(hard-?code|mock|fake|stub|bypass|skip))", re.I)
JS_DEBUG_WARN = re.compile(r"\bconsole\.(log|debug|trace|dir|table|time|timeEnd)\s*\(")
JS_DEBUG_FAIL = re.compile(r"^\s*debugger\s*;?\s*$")
PY_PRINT = re.compile(r"^\s*print\s*\(")
PY_DEBUG_FAIL = re.compile(r"(\bbreakpoint\s*\(\s*\)|\b(i?pdb|pudb)\.set_trace\s*\(|^\s*import\s+(i?pdb|pudb)\b|^\s*from\s+i?pdb\s+import)")


# ---------------------------------------------------------------- helpers
def glob_re(pattern):
    p = pattern.strip()
    if p.startswith("./"):
        p = p[2:]
    out, i = "", 0
    while i < len(p):
        if p.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
            continue
        if p.startswith("**", i):
            out += ".*"
            i += 2
            continue
        c = p[i]
        out += "[^/]*" if c == "*" else "[^/]" if c == "?" else re.escape(c)
        i += 1
    if p.endswith("/"):
        out += ".*"
    return re.compile("^" + out + "$")


def matches(path, patterns):
    for pat in patterns or []:
        if not pat:
            continue
        if glob_re(pat).match(path):
            return True
        if "/" not in pat.rstrip("/") and glob_re(pat).match(path.rsplit("/", 1)[-1]):
            return True
        if not any(ch in pat for ch in "*?") and path.startswith(pat.strip("/").lstrip("./") + "/"):
            return True
    return False


def ext(path):
    base = path.rsplit("/", 1)[-1]
    return "." + base.rsplit(".", 1)[-1].lower() if "." in base else ""


def is_test(path):
    return bool(TEST_RE.search(path))


def is_comment(line):
    s = line.strip()
    return s.startswith(("#", "//", "/*", "*", "{/*", "<!--"))


def norm(name):
    return re.sub(r"[-_.]+", "_", name.strip().lower())


def read_text(repo, rel, limit=1500000):
    try:
        path = os.path.join(repo, rel)
        if os.path.getsize(path) > limit:
            return ""
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def repo_files(repo, cap=25000):
    out = []
    for root, dirs, files in os.walk(repo):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in sorted(files):
            rel = os.path.relpath(os.path.join(root, f), repo).replace(os.sep, "/")
            out.append(rel)
            if len(out) >= cap:
                return out
    return out


def loose_json(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"(?m)(^|[^:\"'])//.*$", r"\1", text)
    text = re.sub(r",(\s*[}\]])", r"\1", text)
    try:
        return json.loads(text)
    except ValueError:
        return {}


# ---------------------------------------------------------------- diff
def new_file_entry(path=None):
    return {"path": path, "old": path, "status": "modified", "added": [], "removed": [], "binary": False, "hunks": 0}


def parse_diff(text):
    files, cur = [], None
    old_left = new_left = 0
    newline = 0
    for raw in text.splitlines():
        in_hunk = old_left > 0 or new_left > 0
        if in_hunk and cur is not None:
            if raw.startswith("+"):
                cur["added"].append((newline, raw[1:]))
                newline += 1
                new_left -= 1
                continue
            if raw.startswith("-"):
                cur["removed"].append(raw[1:])
                old_left -= 1
                continue
            if raw.startswith(" ") or raw == "":
                newline += 1
                old_left -= 1
                new_left -= 1
                continue
            if raw.startswith("\\"):
                continue
            old_left = new_left = 0
        if raw.startswith("diff --git "):
            cur = new_file_entry()
            files.append(cur)
            m = re.match(r"diff --git a/(.*?) b/(.*)$", raw)
            if m:
                cur["old"], cur["path"] = m.group(1), m.group(2)
            continue
        if raw.startswith("\\"):
            continue
        if raw.startswith("--- "):
            if cur is None or cur["hunks"] > 0:
                cur = new_file_entry()
                files.append(cur)
            p = raw[4:].split("\t")[0].strip()
            if p == "/dev/null":
                cur["status"] = "added"
            else:
                cur["old"] = p[2:] if p.startswith(("a/", "b/")) else p
            continue
        if cur is None:
            continue
        if raw.startswith("+++ "):
            p = raw[4:].split("\t")[0].strip()
            if p == "/dev/null":
                cur["status"] = "deleted"
                cur["path"] = cur["path"] or cur["old"]
            else:
                cur["path"] = p[2:] if p.startswith(("a/", "b/")) else p
        elif raw.startswith("new file mode"):
            cur["status"] = "added"
        elif raw.startswith("deleted file mode"):
            cur["status"] = "deleted"
        elif raw.startswith("rename to "):
            cur["path"] = raw[len("rename to "):].strip()
            cur["status"] = "renamed"
        elif raw.startswith("Binary files") or raw.startswith("GIT binary patch"):
            cur["binary"] = True
        elif raw.startswith("@@"):
            m = re.match(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", raw)
            if m:
                old_left = int(m.group(2)) if m.group(2) is not None else 1
                new_left = int(m.group(4)) if m.group(4) is not None else 1
                newline = int(m.group(3))
                cur["hunks"] += 1
    for f in files:
        if not f["path"]:
            f["path"] = f["old"] or "?"
    return [f for f in files if f["path"] != "?"]


def git(repo, *args):
    r = subprocess.run(["git", "-C", repo] + list(args), capture_output=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "git failed").strip())
    return r.stdout


def collect_diff(repo, args):
    if args.diff:
        if args.diff == "-":
            return parse_diff(sys.stdin.read()), "stdin"
        with open(args.diff, "r", encoding="utf-8", errors="replace") as fh:
            return parse_diff(fh.read()), "diff file " + os.path.basename(args.diff)
    base_flags = ["diff", "--no-color", "--no-ext-diff", "-M"]
    if args.staged:
        return parse_diff(git(repo, *(base_flags + ["--cached"]))), "git staged changes"
    if args.base:
        return parse_diff(git(repo, *(base_flags + [args.base]))), "git diff " + args.base
    try:
        text = git(repo, *(base_flags + ["HEAD"]))
        source = "git working tree vs HEAD"
    except RuntimeError:
        text = git(repo, *(base_flags + ["--cached"]))
        source = "git staged changes (no HEAD yet)"
    files = parse_diff(text)
    known = {f["path"] for f in files}
    for rel in git(repo, "ls-files", "--others", "--exclude-standard").splitlines():
        rel = rel.strip()
        if not rel or rel in known:
            continue
        entry = new_file_entry(rel)
        entry["status"] = "added"
        content = read_text(repo, rel)
        if "\x00" in content:
            entry["binary"] = True
        else:
            entry["added"] = list(enumerate(content.splitlines(), 1))
        files.append(entry)
    return files, source + " + untracked files"


# ---------------------------------------------------------------- manifests
def py_declared(repo, files):
    names, found = set(), False
    for rel in files:
        base = rel.rsplit("/", 1)[-1]
        is_req = base.startswith("requirements") and base.endswith((".txt", ".in"))
        if not (is_req or base in ("pyproject.toml", "setup.cfg", "setup.py", "Pipfile")):
            continue
        found = True
        text = read_text(repo, rel)
        if is_req:
            for line in text.splitlines():
                line = line.split("#", 1)[0].strip()
                m = re.match(r"([A-Za-z0-9][A-Za-z0-9._-]*)", line)
                if line and not line.startswith("-") and m:
                    names.add(norm(m.group(1)))
            continue
        for m in re.finditer(r"[\"']([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(?=[<>=!~;@ \"'])", text):
            names.add(norm(m.group(1)))
        section = None
        for line in text.splitlines():
            s = line.strip()
            if s.startswith("["):
                section = s.lower()
                continue
            if section and ("dependencies" in section or section in ("[packages]", "[dev-packages]")):
                m = re.match(r"([A-Za-z0-9][A-Za-z0-9._-]*)\s*=", s)
                if m:
                    names.add(norm(m.group(1)))
            if base == "setup.cfg" and line.startswith((" ", "\t")):
                m = re.match(r"([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:[<>=!~\[]|$)", s)
                if m:
                    names.add(norm(m.group(1)))
    return found, names


def py_local_modules(files):
    mods = set()
    for rel in files:
        if rel.endswith(".py"):
            parts = rel.split("/")
            mods.add(parts[-1][:-3])
            mods.update(parts[:-1])
    return mods


def py_import_ok(top, declared, local):
    if top in STDLIB or top in local:
        return True
    n = norm(top)
    if n in declared or ("python_" + n) in declared or ("py" + n) in declared or (n + "_python") in declared:
        return True
    if any(norm(d) in declared for d in PY_ALIASES.get(top, [])):
        return True
    return any(d.startswith(n + "_") for d in declared)


def js_declared(repo, files):
    names, found, aliases = set(), False, ["@/", "~/", "#", "$lib", "$app", "virtual:"]
    for rel in files:
        base = rel.rsplit("/", 1)[-1]
        if base == "package.json":
            found = True
            data = loose_json(read_text(repo, rel))
            if isinstance(data, dict):
                if isinstance(data.get("name"), str):
                    names.add(data["name"])
                for key in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
                    if isinstance(data.get(key), dict):
                        names.update(data[key].keys())
                if isinstance(data.get("imports"), dict):
                    aliases.extend(k.split("*")[0] for k in data["imports"])
        elif re.match(r"(ts|js)config(\.[\w-]+)?\.json$", base):
            data = loose_json(read_text(repo, rel))
            paths = (data.get("compilerOptions") or {}).get("paths") if isinstance(data, dict) else None
            if isinstance(paths, dict):
                aliases.extend(k.split("*")[0] for k in paths if k.split("*")[0])
        elif re.match(r"(vite|vitest|nuxt|svelte|astro)\.config\.\w+$", base):
            for m in re.finditer(r"""['"]?(@?[\w$~-]+(?:/[\w-]+)?)['"]?\s*:\s*(?:path\.)?(?:resolve|fileURLToPath|join)\(""", read_text(repo, rel)):
                aliases.append(m.group(1))
    return found, names, [a for a in aliases if a]


def js_pkg(spec):
    if spec.startswith("@"):
        parts = spec.split("/")
        return "/".join(parts[:2]) if len(parts) > 1 else spec
    return spec.split("/")[0]


def js_import_ok(spec, declared, aliases):
    spec = spec.split("?")[0]
    if not spec or spec.startswith((".", "/", "node:", "bun:", "http:", "https:", "data:", "jsr:", "npm:")):
        return True
    if any(spec == a.rstrip("/") or spec.startswith(a) for a in aliases):
        return True
    pkg = js_pkg(spec)
    if pkg in NODE_BUILTINS or pkg in declared:
        return True
    if pkg.startswith("@types/"):
        return True
    return False


# ---------------------------------------------------------------- analysis
def finding(check, sev, file, line, msg, snippet=""):
    return {"check": check, "severity": sev, "file": file, "line": line, "message": msg,
            "snippet": snippet.strip()[:160]}


PRO_URL = "https://payhip.com/b/D7KlX"
PRO_CHECKS = [
    ("SG04", "Scope guard: files outside the task, forbidden paths"),
    ("SG06", "Code changed without a test change"),
    ("SG07", "Silenced type / lint checks (@ts-ignore, as any, noqa)"),
    ("SG08", "Swallowed errors (empty catch, except: pass)"),
    ("SG09", "Commented-out code blocks"),
    ("SG10", "Unused new functions"),
    ("SG11", "Risky files: .env, lockfile without manifest, CI, migrations, deletions"),
    ("SG12", "Test sabotage: deleted tests, .only, expect(true).toBe(true), removed assertions"),
]


def analyse(repo, files, cfg):
    F = {cid: [] for cid, _ in CHECKS}
    skipped = {}
    all_files = repo_files(repo)
    py_found, py_decl = py_declared(repo, all_files)
    py_local = py_local_modules(all_files)
    js_found, js_decl, js_alias = js_declared(repo, all_files)
    total_changed = 0
    for f in files:
        path, e, test = f["path"], ext(f["path"]), is_test(f["path"])
        base = path.rsplit("/", 1)[-1]
        if base not in LOCKFILES and not GENERATED_RE.search(path):
            total_changed += len(f["added"]) + len(f["removed"])
        if e not in CODE_EXT:
            continue
        is_py, is_js = e in PY_EXT, e in JS_EXT
        allow_print = matches(path, cfg["allow_print"])
        for ln, t in f["added"]:
            comment = is_comment(t)
            # SG01 hallucinated / undeclared imports
            if not comment:
                if is_py and py_found:
                    m = PY_FROM_RE.match(t)
                    mods = [m.group(1)] if m else []
                    m2 = PY_IMPORT_RE.match(t)
                    if m2:
                        mods = [x.strip().split()[0] for x in m2.group(1).split(",")]
                    for mod in mods:
                        if mod.startswith("."):
                            continue
                        top = mod.split(".")[0]
                        if not py_import_ok(top, py_decl, py_local):
                            F["SG01"].append(finding("SG01", "FAIL", path, ln, "Import '%s' is not in the stdlib, not a local module and not declared in any Python manifest" % top, t))
                if is_js and js_found:
                    for rx in JS_IMPORT_RES:
                        for spec in rx.findall(t):
                            if not js_import_ok(spec, js_decl, js_alias):
                                F["SG01"].append(finding("SG01", "FAIL", path, ln, "Package '%s' is imported but not declared in any package.json" % js_pkg(spec), t))
            # SG02 debug leftovers
            if not comment:
                if is_js and JS_DEBUG_FAIL.search(t):
                    F["SG02"].append(finding("SG02", "FAIL", path, ln, "debugger statement", t))
                elif is_js and not test and not allow_print and JS_DEBUG_WARN.search(t):
                    F["SG02"].append(finding("SG02", "WARN", path, ln, "console debug output", t))
                if is_py and PY_DEBUG_FAIL.search(t):
                    F["SG02"].append(finding("SG02", "FAIL", path, ln, "Debugger breakpoint left in code", t))
                elif is_py and not test and not allow_print and PY_PRINT.search(t):
                    F["SG02"].append(finding("SG02", "WARN", path, ln, "print() debug output", t))
            # SG03 placeholders and truncation
            if comment and TRUNC_RE.search(t):
                F["SG03"].append(finding("SG03", "FAIL", path, ln, "Truncation comment - the AI replaced real code with a placeholder", t))
            elif TODO_RE.search(t):
                F["SG03"].append(finding("SG03", "WARN", path, ln, "New TODO/FIXME", t))
            elif STUB_RE.search(t):
                F["SG03"].append(finding("SG03", "WARN", path, ln, "Stub / placeholder implementation", t))

    # SG05 diff size
    mx, mf = int(cfg["max_changed_lines"]), int(cfg["max_files"])
    if total_changed > 2 * mx:
        F["SG05"].append(finding("SG05", "FAIL", None, None, "%d changed lines (limit %d, hard limit %d)" % (total_changed, mx, 2 * mx)))
    elif total_changed > mx:
        F["SG05"].append(finding("SG05", "WARN", None, None, "%d changed lines (limit %d)" % (total_changed, mx)))
    if len(files) > mf:
        F["SG05"].append(finding("SG05", "WARN", None, None, "%d files changed (limit %d)" % (len(files), mf)))

    lint_ext = PY_EXT | JS_EXT
    if not any(ext(f["path"]) in lint_ext for f in files):
        skipped["SG02"] = "no Python or JavaScript/TypeScript file in the change"
        skipped["SG03"] = "no Python or JavaScript/TypeScript file in the change"
    if not (py_found or js_found):
        skipped["SG01"] = "no package.json or Python manifest found"
    elif not py_found and any(ext(f["path"]) in PY_EXT for f in files):
        F["SG01"].append(finding("SG01", "INFO", None, None, "Python files changed but no requirements/pyproject found - Python imports not verified"))
    elif not js_found and any(ext(f["path"]) in JS_EXT for f in files):
        F["SG01"].append(finding("SG01", "INFO", None, None, "JS/TS files changed but no package.json found - JS imports not verified"))
    return F, skipped, {"files": len(files), "added": sum(len(f["added"]) for f in files),
                        "removed": sum(len(f["removed"]) for f in files)}


def build_report(repo, source, files, cfg):
    F, skipped, stats = analyse(repo, files, cfg)
    checks, counts = [], {"FAIL": 0, "WARN": 0, "INFO": 0}
    for cid, title in CHECKS:
        if cid in skipped and not F[cid]:
            checks.append({"id": cid, "title": title, "status": "SKIP", "note": skipped[cid], "fix": FIX[cid], "findings": []})
            continue
        fs = F[cid]
        for x in fs:
            counts[x["severity"]] += 1
        status = "FAIL" if any(x["severity"] == "FAIL" for x in fs) else "WARN" if any(x["severity"] == "WARN" for x in fs) else "PASS"
        checks.append({"id": cid, "title": title, "status": status, "note": "", "fix": FIX[cid], "findings": fs})
    verdict = "FAIL" if counts["FAIL"] else "WARN" if counts["WARN"] else "PASS"
    gate = {"FAIL": "BLOCK", "WARN": "REVIEW", "PASS": "MERGE"}[verdict]
    status = {k: sum(1 for c in checks if c["status"] == k) for k in ("PASS", "WARN", "FAIL", "SKIP")}
    completed = status["PASS"] + status["WARN"] + status["FAIL"]
    nothing = stats["files"] == 0 or (stats["added"] + stats["removed"] == 0)
    test_files = [f["path"] for f in files if is_test(f["path"])]
    summary = dict(stats, fail=counts["FAIL"], warn=counts["WARN"], info=counts["INFO"],
                   checks_completed=completed, checks_skipped=status["SKIP"],
                   checks_passed=status["PASS"], checks_warned=status["WARN"], checks_failed=status["FAIL"],
                   nothing_to_check=nothing, test_files_changed=test_files)
    return {"tool": TOOL, "version": VERSION, "source": source, "verdict": verdict, "gate": gate,
            "summary": summary, "checks": checks}


def loc(x):
    if not x["file"]:
        return ""
    return x["file"] + (":%d" % x["line"] if x["line"] else "")


def plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def headline(r):
    """Honest one-line result, same wording as the browser demo. Never a merge approval."""
    s = r["summary"]
    if s["nothing_to_check"]:
        return "Nothing to check: no changed lines found in the diff."
    done = plural(s["checks_completed"], "completed Lite check")
    if s["fail"]:
        h = "%s to fix%s in %s." % (plural(s["fail"], "problem"), (" and " + plural(s["warn"], "warning")) if s["warn"] else "", done)
    elif s["warn"]:
        h = "No hard failures. %s to review in %s." % (plural(s["warn"], "warning"), done)
    elif s["checks_completed"]:
        h = "No findings in %s." % done
    else:
        h = "No Lite check could run on this input."
    if s["checks_skipped"]:
        h += " %s skipped." % plural(s["checks_skipped"], "check")
    return h


def render_text(r, limit=25, pro_hint=True):
    s = r["summary"]
    out = ["%s %s - %s" % (r["tool"], r["version"], r["source"]),
           "Result: " + headline(r)]
    if s["nothing_to_check"]:
        out.append("Nothing was checked, so there is no result. Pass a diff with changed lines (git diff, --staged or --base).")
        return "\n".join(out)
    out += ["Counts: checks PASS %d · WARN %d · FAIL %d · SKIPPED %d · not in Lite %d   findings: FAIL %d · WARN %d · INFO %d   files: %d   +%d / -%d lines" % (
                s["checks_passed"], s["checks_warned"], s["checks_failed"], s["checks_skipped"], len(PRO_CHECKS),
                s["fail"], s["warn"], s["info"], s["files"], s["added"], s["removed"]), ""]
    for c in r["checks"]:
        extra = (" - " + c["note"]) if c["note"] else (" - %d finding(s)" % len(c["findings"]) if c["findings"] else "")
        out.append("[%s] %s %s%s" % (c["status"], c["id"], c["title"], extra))
        for x in c["findings"][:limit]:
            out.append("    %-4s %s  %s" % (x["severity"], loc(x), x["message"]))
            if x["snippet"]:
                out.append("         > " + x["snippet"])
        if len(c["findings"]) > limit:
            out.append("    ... +%d more" % (len(c["findings"]) - limit))
        if c["status"] in ("FAIL", "WARN"):
            out.append("    fix: " + c["fix"])
    notes = ["%s skipped: %s" % (c["id"], c["note"]) for c in r["checks"] if c["status"] == "SKIP"]
    if s["test_files_changed"]:
        notes.append("Test changes were not checked (%s). Lite has no test-sabotage check: removed assertions, .only and always-true assertions are SG12 in Slop Gate Pro." % ", ".join(s["test_files_changed"]))
    else:
        notes.append("Lite does not check test changes: removed assertions, .only and always-true assertions are SG12 in Slop Gate Pro.")
    notes.append("This is not a merge approval. %d checks of Slop Gate Pro did not run: %s." % (len(PRO_CHECKS), ", ".join(cid for cid, _ in PRO_CHECKS)))
    out += ["", "Notes:"] + ["  - " + n for n in notes]
    if pro_hint:
        out += ["", "Not checked by Lite (Slop Gate Pro): " + ", ".join(cid for cid, _ in PRO_CHECKS),
                "Pro version: " + PRO_URL]
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="slopgate_lite", description="Free pre-merge check for AI-written diffs (offline, read-only).")
    ap.add_argument("repo", nargs="?", default=".", help="repository root (default: .)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--diff", help="read a unified diff from FILE ('-' = stdin) instead of git")
    g.add_argument("--base", help="compare the working tree against this git ref (e.g. main)")
    g.add_argument("--staged", action="store_true", help="check only staged changes (pre-commit)")
    ap.add_argument("--max-lines", type=int, help="changed-line limit (default 400; FAIL above 2x)")
    ap.add_argument("--max-files", type=int, help="changed-file limit (default 15)")
    ap.add_argument("--no-pro-hint", action="store_true", help="hide the line about the Pro checks")
    ap.add_argument("--version", action="version", version="%s %s" % (TOOL, VERSION))
    args = ap.parse_args(argv)
    repo = os.path.abspath(args.repo)
    if not os.path.isdir(repo):
        print("error: not a directory: " + repo, file=sys.stderr)
        return 2
    cfg = json.loads(json.dumps(DEFAULT_CFG))
    if args.max_lines:
        cfg["max_changed_lines"] = args.max_lines
    if args.max_files:
        cfg["max_files"] = args.max_files
    try:
        files, source = collect_diff(repo, args)
    except (RuntimeError, OSError, ValueError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    report = build_report(repo, source, files, cfg)
    print(render_text(report, pro_hint=not args.no_pro_hint))
    if report["summary"]["nothing_to_check"]:
        return 3
    return 1 if report["verdict"] == "FAIL" else 0


if __name__ == "__main__":
    sys.exit(main())
