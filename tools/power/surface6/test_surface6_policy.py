#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Offline unit tests for surface6_policy.py."""

from __future__ import annotations

import io
from contextlib import redirect_stdout
import json
from pathlib import Path
import tempfile
import unittest

import surface6_policy as s6


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


class Surface6PolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.sys_root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _populate_sl3_fixture(self) -> None:
        _write(self.sys_root / "firmware/acpi/platform_profile", "balanced")

        # RAPL MSR + MMIO matching Termisk.json
        for prefix in ("intel-rapl:0", "intel-rapl-mmio:0"):
            base = self.sys_root / f"class/powercap/{prefix}"
            _write(base / "name", "package-0")
            _write(base / "enabled", "1")
            _write(base / "constraint_0_power_limit_uw", "25000000")
            _write(base / "constraint_0_max_power_uw", "25000000")
            _write(base / "constraint_1_power_limit_uw", "61000000")
            _write(base / "constraint_1_max_power_uw", "61000000")
            _write(base / "constraint_2_power_limit_uw", "117000000")

        # DPTF & thermal zones
        _write(self.sys_root / "class/thermal/thermal_zone7/type", "INT3400 Thermal")
        _write(self.sys_root / "class/thermal/thermal_zone7/mode", "enabled")
        _write(self.sys_root / "class/thermal/thermal_zone7/policy", "user_space")
        _write(self.sys_root / "class/thermal/thermal_zone7/temp", "20000")

        _write(self.sys_root / "class/thermal/thermal_zone12/type", "B0D4")
        _write(self.sys_root / "class/thermal/thermal_zone12/mode", "enabled")
        _write(self.sys_root / "class/thermal/thermal_zone12/policy", "user_space")
        _write(self.sys_root / "class/thermal/thermal_zone12/temp", "65000")
        _write(self.sys_root / "class/thermal/thermal_zone12/trip_point_0_type", "critical")
        _write(self.sys_root / "class/thermal/thermal_zone12/trip_point_0_temp", "104050")
        _write(self.sys_root / "class/thermal/cooling_device10/type", "TCC Offset")
        _write(self.sys_root / "class/thermal/cooling_device10/cur_state", "10")

        # Battery without charge_control_end_threshold
        _write(self.sys_root / "class/power_supply/BAT1/status", "Discharging")
        _write(self.sys_root / "class/power_supply/BAT1/capacity", "82")

        # hwmon without surface_fan
        _write(self.sys_root / "class/hwmon/hwmon0/name", "acpitz")
        _write(self.sys_root / "class/hwmon/hwmon5/name", "coretemp")

        # S0ix baseline
        _write(self.sys_root / "power/mem_sleep", "[s2idle]")
        _write(
            self.sys_root / "devices/system/clocksource/clocksource0/current_clocksource",
            "tsc",
        )
        _write(self.sys_root / "kernel/debug/pmc_core/slp_s0_residency_usec", "123456")
        _write(
            self.sys_root / "kernel/debug/pmc_core/ltr_show",
            "SOUTHPORT_A\tLTR: RAW: 0x0\nXHCI\tLTR: RAW: 0x0\n",
        )

    def test_sl3_report_and_thermal_protection(self) -> None:
        self._populate_sl3_fixture()
        report = s6.build_report(self.sys_root)

        self.assertEqual(report["platform_profile"], "balanced")
        self.assertTrue(report["dptf_thermal"]["dptf_applicable"])
        self.assertTrue(report["dptf_thermal"]["thermal_protection_intact"])
        self.assertEqual(report["dptf_thermal"]["tcc_offset"], 10)

        bat = report["battery_charge_limit"]["batteries"][0]
        self.assertFalse(bat["kernel_charge_limit_supported"])
        self.assertEqual(bat["reason"], "unsupported_without_verified_sam_spec")

        self.assertFalse(report["fan_hwmon"]["surface_fan_bound"])
        self.assertTrue(report["s0ix_readiness"]["s2idle_active"])
        self.assertEqual(report["s0ix_readiness"]["blockers"], [])

    def test_rapl_clamps_to_firmware_ceilings(self) -> None:
        self._populate_sl3_fixture()
        # Lower firmware ceiling to 18W PL1 / 40W PL2 on MSR
        _write(
            self.sys_root / "class/powercap/intel-rapl:0/constraint_0_max_power_uw",
            "18000000",
        )
        _write(
            self.sys_root / "class/powercap/intel-rapl:0/constraint_1_max_power_uw",
            "40000000",
        )
        domains = s6.inspect_rapl(self.sys_root)
        plan = s6.plan_rapl_for_profile("performance", domains)
        msr_action = [a for a in plan["actions"] if a["zone"] == "intel-rapl:0"][0]
        self.assertEqual(msr_action["target_pl1_uw"], 18_000_000)
        self.assertEqual(msr_action["target_pl2_uw"], 40_000_000)

    def test_fan_hwmon_and_charge_limit_when_exposed(self) -> None:
        self._populate_sl3_fixture()
        _write(self.sys_root / "class/hwmon/hwmon6/name", "surface_fan")
        _write(self.sys_root / "class/hwmon/hwmon6/fan1_input", "2450")
        _write(self.sys_root / "class/hwmon/hwmon7/name", "surface_temp")
        _write(
            self.sys_root / "class/power_supply/BAT1/charge_control_end_threshold",
            "80",
        )

        fan = s6.inspect_fan_hwmon(self.sys_root)
        self.assertTrue(fan["surface_fan_bound"])
        self.assertTrue(fan["surface_temp_bound"])
        sf = [d for d in fan["devices"] if d["name"] == "surface_fan"][0]
        self.assertEqual(sf["fans_rpm"]["fan1_input"], 2450)

        bat = s6.inspect_battery_charge_limit(self.sys_root)["batteries"][0]
        self.assertTrue(bat["kernel_charge_limit_supported"])
        self.assertEqual(bat["charge_control_end_threshold"], 80)

    def test_s0ix_blocker_detection(self) -> None:
        self._populate_sl3_fixture()
        _write(self.sys_root / "power/mem_sleep", "s2idle [deep]")
        _write(
            self.sys_root / "devices/system/clocksource/clocksource0/current_clocksource",
            "hpet",
        )
        _write(
            self.sys_root / "kernel/debug/pmc_core/ltr_show",
            "XDCI\tLTR: RAW: 0x90000001\n",
        )
        s0ix = s6.inspect_s0ix_readiness(self.sys_root)
        self.assertFalse(s0ix["s2idle_active"])
        self.assertEqual(len(s0ix["blockers"]), 2)
        self.assertEqual(len(s0ix["ltr_active_ips"]), 1)

    def test_cli_json_output(self) -> None:
        self._populate_sl3_fixture()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = s6.main(["--sysfs-root", str(self.sys_root), "--profile", "low-power"])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertEqual(data["platform_profile"], "low-power")
        self.assertEqual(len(data["rapl_plan"]["actions"]), 2)


if __name__ == "__main__":
    unittest.main()
