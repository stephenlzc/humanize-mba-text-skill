# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""Run the public evaluation gate as part of `unittest discover`."""

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class PublicEvalGateTest(unittest.TestCase):
    def test_evals_script_passes(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "evals" / "run_evals.py")],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, f"evals failed:\n{proc.stdout}\n{proc.stderr}")


if __name__ == "__main__":
    unittest.main()
