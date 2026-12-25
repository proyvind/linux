#!/usr/bin/env python3
"""Verification tests for surface8 Kconfig fragments and build matrix."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[4]
MATRIX_SCRIPT = REPO_ROOT / "scripts/surface8/surface8_matrix.py"


class TestSurface8Matrix(unittest.TestCase):
    """Verify toolchain probing, Kconfig gating, and measured matrix output."""

    def test_probe_only_json(self):
        proc = subprocess.run(
            [sys.executable, str(MATRIX_SCRIPT), "--src", str(REPO_ROOT), "--out", "/tmp/s8-probe-test", "--probe-only"],
            text=True,
            capture_output=True,
            check=True,
        )
        data = json.loads(proc.stdout)
        self.assertTrue(data["capabilities"]["gcc_native_baseline"])
        self.assertTrue(data["capabilities"]["clang_native_no_lto"])
        self.assertTrue(data["capabilities"]["clang_autofdo_prep"])
        self.assertTrue(data["capabilities"]["clang_propeller_prep"])
        self.assertIn("lld_llvm_binutils", data["external_sources"])
        self.assertEqual(data["external_sources"]["lld_llvm_binutils"]["license"], "Apache-2.0 WITH LLVM-exception")
        self.assertEqual(data["external_sources"]["autofdo_create_llvm_prof"]["license"], "Apache-2.0")

    def test_kconfig_fragments_exist(self):
        gcc_frag = (REPO_ROOT / "arch/x86/configs/surface8_gcc_native.config").read_text(encoding="utf-8")
        clang_frag = (REPO_ROOT / "arch/x86/configs/surface8_clang_thinlto.config").read_text(encoding="utf-8")
        self.assertIn("CONFIG_X86_NATIVE_CPU=y", gcc_frag)
        self.assertIn("CONFIG_LTO_NONE=y", gcc_frag)
        self.assertIn("CONFIG_LTO_CLANG_THIN=y", clang_frag)
        self.assertIn("CONFIG_AUTOFDO_CLANG=y", clang_frag)
        self.assertIn("CONFIG_PROPELLER_CLANG=y", clang_frag)

    def test_matrix_report_if_present(self):
        report_env = os.environ.get("SURFACE8_MATRIX_REPORT")
        if not report_env:
            self.skipTest("SURFACE8_MATRIX_REPORT not set")
        report = json.loads(Path(report_env).read_text(encoding="utf-8"))
        by_name = {v["name"]: v for v in report["variants"]}
        self.assertEqual(by_name["gcc-native"]["status"], "ok")
        self.assertEqual(by_name["gcc-native"]["kconfig"]["CONFIG_CC_IS_GCC"], "y")
        self.assertEqual(by_name["gcc-native"]["kconfig"]["CONFIG_X86_NATIVE_CPU"], "y")
        self.assertTrue(all(by_name["gcc-native"]["verified_flags"].values()))

        self.assertEqual(by_name["clang-native"]["status"], "ok")
        self.assertEqual(by_name["clang-native"]["kconfig"]["CONFIG_CC_IS_CLANG"], "y")
        self.assertEqual(by_name["clang-native"]["kconfig"]["CONFIG_AS_IS_LLVM"], "y")

        prep = by_name["clang-autofdo-propeller-prep"]
        self.assertEqual(prep["status"], "ok")
        self.assertEqual(prep["kconfig"]["CONFIG_AUTOFDO_CLANG"], "y")
        self.assertEqual(prep["kconfig"]["CONFIG_PROPELLER_CLANG"], "y")
        self.assertTrue(all(prep["verified_flags"].values()))
        if not report["probe"]["capabilities"]["clang_thinlto"]:
            self.assertEqual(prep["kconfig"]["CONFIG_LTO_NONE"], "y")
            self.assertNotIn("CONFIG_LTO_CLANG_THIN", prep["kconfig"])
            self.assertEqual(by_name["clang-thinlto"]["status"], "blocked_missing_toolchain")


if __name__ == "__main__":
    unittest.main()
