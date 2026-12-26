"""Ensure project Python files parse cleanly on Python 3.11+.

Catches PEP 701 (Python 3.12+) backslashes inside f-string expressions even when
tests are run locally on Python 3.12/3.13 (where ast.parse accepts them).
"""

import ast
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Python311SyntaxCompatTest(unittest.TestCase):
    def test_no_pep701_backslashes_in_fstring_expressions(self):
        py_files = [
            f for f in subprocess.check_output(["git", "ls-files", "*.py"], cwd=str(ROOT), text=True).splitlines()
            if (ROOT / f).is_file()
        ]
        offenders = []
        for rel in py_files:
            src = (ROOT / rel).read_text(encoding="utf-8")
            tree = ast.parse(src, filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.FormattedValue):
                    seg = ast.get_source_segment(src, node.value) or ""
                    if "\\" in seg:
                        offenders.append(f"{rel}:{node.lineno} -> {seg}")
        self.assertEqual(offenders, [], "PEP 701 backslash in f-string (breaks Python 3.11): " + "; ".join(offenders))


if __name__ == "__main__":
    unittest.main()
