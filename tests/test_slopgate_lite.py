import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(ROOT, "scripts", "slopgate_lite.py")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import slopgate_lite as sg  # noqa: E402


def make_diff(path, lines):
    head = ["diff --git a/%s b/%s" % (path, path), "--- a/" + path, "+++ b/" + path, "@@ -1,0 +1,%d @@" % len(lines)]
    return "\n".join(head + ["+" + l for l in lines]) + "\n"


class Lite(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp()
        self.write("package.json", json.dumps({"dependencies": {"react": "18"}}))
        self.write("requirements.txt", "requests==2.32.3\n")

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True)

    def write(self, rel, text):
        p = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(text)

    def run_lite(self, diff, *extra):
        self.write("x.diff", diff)
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = sg.main([self.repo, "--diff", os.path.join(self.repo, "x.diff")] + list(extra))
        return code, buf.getvalue()

    def test_hallucinated_python_import_fails(self):
        code, out = self.run_lite(make_diff("app/report.py", ["import pandas as pd"]))
        self.assertEqual(code, 1)
        self.assertIn("Import 'pandas'", out)

    def test_declared_and_stdlib_imports_pass(self):
        code, out = self.run_lite(make_diff("app/report.py", ["import os", "import requests"]))
        self.assertEqual(code, 0)
        self.assertIn("[PASS] SG01", out)

    def test_undeclared_js_package_fails(self):
        code, out = self.run_lite(make_diff("src/a.ts", ['import { x } from "left-padder-pro";', 'import React from "react";']))
        self.assertEqual(code, 1)
        self.assertIn("left-padder-pro", out)
        self.assertNotIn("'react'", out)

    def test_debugger_and_breakpoint(self):
        code, out = self.run_lite(make_diff("src/a.js", ["debugger;"]))
        self.assertEqual(code, 1)
        self.assertIn("debugger statement", out)

    def test_truncation_comment_fails(self):
        code, out = self.run_lite(make_diff("src/a.ts", ["// ... rest of the code unchanged"]))
        self.assertEqual(code, 1)
        self.assertIn("Truncation comment", out)

    def test_diff_size_warns(self):
        code, out = self.run_lite(make_diff("src/a.ts", ["const a%d = %d;" % (i, i) for i in range(30)]), "--max-lines", "20")
        self.assertEqual(code, 0)
        self.assertIn("[WARN] SG05", out)

    def test_pro_checks_not_in_lite(self):
        code, out = self.run_lite(make_diff("src/a.test.ts", ['it.only("x", () => { expect(true).toBe(true); });']))
        self.assertEqual(code, 0)
        self.assertNotIn("Tautological", out)
        self.assertIn("Not checked by Lite", out)

    def test_demo_cli(self):
        r = subprocess.run([sys.executable, SCRIPT, os.path.join(ROOT, "demo", "repo"), "--diff", os.path.join(ROOT, "demo", "demo.diff")],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAIL 4", r.stdout)


if __name__ == "__main__":
    unittest.main()
