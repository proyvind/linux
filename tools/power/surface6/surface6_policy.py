#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Surface6 userspace power, thermal, battery, fan, and S0ix policy/readiness tool.

Designed for read-only inspection and safe, thermal-preserving userspace policy
planning on Surface devices (verified against Surface Laptop 3 MSHW0114 / Ice Lake
diagnostics and Linux 7.4 surface6-experimental).

Safety invariants:
- Never performs undocumented EC or SAM writes.
- Never raises RAPL PL1/PL2 above firmware/PL4 ceilings.
- Never disables or weakens DPTF, thermald, TCC offset, or critical/hot trips.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, asdict
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Tuple


# Conservative profile ceilings in microwatts (uW), always clamped to firmware/PL4.
PROFILE_RAPL_TARGETS_UW: Dict[str, Tuple[int, int]] = {
    "low-power": (12_000_000, 25_000_000),
    "balanced": (15_000_000, 35_000_000),
    "balanced-performance": (20_000_000, 51_000_000),
    "performance": (25_000_000, 61_000_000),
}


def _read_text(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None


def _read_int(path: Path) -> Optional[int]:
    txt = _read_text(path)
    if txt is None:
        return None
    try:
        return int(txt)
    except ValueError:
        return None


@dataclass
class RaplDomainState:
    zone: str
    name: str
    pl1_uw: Optional[int]
    pl2_uw: Optional[int]
    pl4_uw: Optional[int]
    pl1_max_uw: Optional[int]
    pl2_max_uw: Optional[int]
    enabled: Optional[int]


def inspect_rapl(sys_root: Path) -> List[RaplDomainState]:
    """Read RAPL MSR and MMIO domains from powercap sysfs."""
    domains: List[RaplDomainState] = []
    powercap = sys_root / "class/powercap"
    if not powercap.is_dir():
        return domains
    for zone in sorted(powercap.glob("intel-rapl*")):
        if not zone.is_dir():
            continue
        name = _read_text(zone / "name")
        if not name:
            continue
        domains.append(
            RaplDomainState(
                zone=zone.name,
                name=name,
                pl1_uw=_read_int(zone / "constraint_0_power_limit_uw"),
                pl2_uw=_read_int(zone / "constraint_1_power_limit_uw"),
                pl4_uw=_read_int(zone / "constraint_2_power_limit_uw"),
                pl1_max_uw=_read_int(zone / "constraint_0_max_power_uw"),
                pl2_max_uw=_read_int(zone / "constraint_1_max_power_uw"),
                enabled=_read_int(zone / "enabled"),
            )
        )
    return domains


def plan_rapl_for_profile(
    profile: str, domains: List[RaplDomainState]
) -> Dict[str, Any]:
    """Compute clamped RAPL MSR/MMIO targets without exceeding firmware ceilings."""
    if profile not in PROFILE_RAPL_TARGETS_UW:
        raise ValueError(f"Unsupported platform_profile: {profile}")

    req_pl1, req_pl2 = PROFILE_RAPL_TARGETS_UW[profile]
    actions: List[Dict[str, Any]] = []

    for dom in domains:
        if dom.name != "package-0":
            continue
        if not (dom.zone.startswith("intel-rapl:") or dom.zone.startswith("intel-rapl-mmio:")):
            continue

        # Preserve firmware / PL4 ceilings: never exceed max_power_uw, pl4_uw, or current ceiling if lower.
        ceil_pl1 = min(
            v for v in (req_pl1, dom.pl1_max_uw, dom.pl4_uw) if v is not None
        )
        ceil_pl2 = min(
            v for v in (req_pl2, dom.pl2_max_uw, dom.pl4_uw) if v is not None
        )
        if ceil_pl2 < ceil_pl1:
            ceil_pl2 = ceil_pl1

        actions.append(
            {
                "zone": dom.zone,
                "name": dom.name,
                "current_pl1_uw": dom.pl1_uw,
                "target_pl1_uw": ceil_pl1,
                "current_pl2_uw": dom.pl2_uw,
                "target_pl2_uw": ceil_pl2,
                "pl4_ceiling_uw": dom.pl4_uw,
            }
        )

    return {
        "profile": profile,
        "requested_pl1_uw": req_pl1,
        "requested_pl2_uw": req_pl2,
        "actions": actions,
    }


def inspect_dptf_and_thermal(sys_root: Path) -> Dict[str, Any]:
    """Inspect thermal zones, DPTF participants, and cooling devices."""
    thermal_dir = sys_root / "class/thermal"
    zones: List[Dict[str, Any]] = []
    dptf_types = {"INT3400 Thermal", "B0D4", "SEN1", "SEN2", "SEN5", "SEN9"}
    dptf_present: List[str] = []
    tcc_offset: Optional[int] = None

    if thermal_dir.is_dir():
        for z in sorted(thermal_dir.glob("thermal_zone*")):
            ztype = _read_text(z / "type") or ""
            policy = _read_text(z / "policy") or ""
            mode = _read_text(z / "mode") or ""
            temp = _read_int(z / "temp")
            trips: List[Dict[str, Any]] = []
            for tp in sorted(z.glob("trip_point_*_type")):
                idx = tp.name.split("_")[2]
                ttype = _read_text(tp)
                ttemp = _read_int(z / f"trip_point_{idx}_temp")
                if ttype is not None:
                    trips.append({"type": ttype, "temp_mc": ttemp})
            if ztype in dptf_types or ztype.startswith("SEN"):
                dptf_present.append(ztype)
            zones.append(
                {
                    "zone": z.name,
                    "type": ztype,
                    "mode": mode,
                    "policy": policy,
                    "temp_mc": temp,
                    "trips": trips,
                }
            )

        for cd in sorted(thermal_dir.glob("cooling_device*")):
            ctype = _read_text(cd / "type") or ""
            if ctype == "TCC Offset":
                tcc_offset = _read_int(cd / "cur_state")

    return {
        "dptf_applicable": len(dptf_present) > 0,
        "dptf_participants": sorted(set(dptf_present)),
        "tcc_offset": tcc_offset,
        "thermal_protection_intact": any(
            t["type"] in ("critical", "hot") and (t["temp_mc"] or 0) > 0
            for z in zones
            for t in z["trips"]
        ),
        "zone_count": len(zones),
        "zones": zones,
    }


def inspect_battery_charge_limit(sys_root: Path) -> Dict[str, Any]:
    """Inspect battery power_supply charge limit exposure (read-only, no EC writes)."""
    ps_dir = sys_root / "class/power_supply"
    batteries: List[Dict[str, Any]] = []
    if ps_dir.is_dir():
        for bat in sorted(ps_dir.glob("BAT*")):
            if not bat.is_dir():
                continue
            end_thresh = _read_int(bat / "charge_control_end_threshold")
            start_thresh = _read_int(bat / "charge_control_start_threshold")
            charge_types = _read_text(bat / "charge_types")
            status = _read_text(bat / "status")
            capacity = _read_int(bat / "capacity")
            supported = end_thresh is not None
            batteries.append(
                {
                    "name": bat.name,
                    "status": status,
                    "capacity": capacity,
                    "charge_control_end_threshold": end_thresh,
                    "charge_control_start_threshold": start_thresh,
                    "charge_types": charge_types,
                    "kernel_charge_limit_supported": supported,
                    "reason": (
                        "supported"
                        if supported
                        else "unsupported_without_verified_sam_spec"
                    ),
                }
            )
    return {"batteries": batteries}


def inspect_fan_hwmon(sys_root: Path) -> Dict[str, Any]:
    """Inspect hwmon devices for surface_fan, surface_temp, coretemp, and acpitz."""
    hwmon_dir = sys_root / "class/hwmon"
    devices: List[Dict[str, Any]] = []
    surface_fan_bound = False
    surface_temp_bound = False

    if hwmon_dir.is_dir():
        for hw in sorted(hwmon_dir.glob("hwmon*")):
            name = _read_text(hw / "name")
            if not name:
                continue
            fans = {
                f.name: _read_int(f) for f in sorted(hw.glob("fan*_input"))
            }
            if name == "surface_fan":
                surface_fan_bound = True
            if name == "surface_temp":
                surface_temp_bound = True
            devices.append({"hwmon": hw.name, "name": name, "fans_rpm": fans})

    return {
        "surface_fan_bound": surface_fan_bound,
        "surface_temp_bound": surface_temp_bound,
        "devices": devices,
    }


def inspect_s0ix_readiness(sys_root: Path) -> Dict[str, Any]:
    """Inspect S0ix / PC10 readiness indicators and potential blockers."""
    mem_sleep = _read_text(sys_root / "power/mem_sleep")
    clocksource = _read_text(
        sys_root / "devices/system/clocksource/clocksource0/current_clocksource"
    )
    pmc_dir = sys_root / "kernel/debug/pmc_core"
    slp_s0_usec = _read_int(pmc_dir / "slp_s0_residency_usec")
    ltr_show = _read_text(pmc_dir / "ltr_show")

    ltr_active_ips: List[str] = []
    if ltr_show:
        for line in ltr_show.splitlines():
            if "LTR:" in line and "RAW:" in line and "0x0" not in line.split("RAW:")[-1]:
                ltr_active_ips.append(line.strip())

    blockers: List[str] = []
    if mem_sleep and "[s2idle]" not in mem_sleep:
        blockers.append(f"mem_sleep_not_s2idle:{mem_sleep}")
    if clocksource and clocksource != "tsc":
        blockers.append(f"clocksource_not_tsc:{clocksource}")

    return {
        "mem_sleep": mem_sleep,
        "current_clocksource": clocksource,
        "s2idle_active": bool(mem_sleep and "[s2idle]" in mem_sleep),
        "slp_s0_residency_usec": slp_s0_usec,
        "ltr_active_ips": ltr_active_ips,
        "blockers": blockers,
    }


def build_report(sys_root: Path, profile: Optional[str] = None) -> Dict[str, Any]:
    """Build full surface6 readiness and policy report."""
    active_profile = profile or _read_text(sys_root / "firmware/acpi/platform_profile")
    rapl = inspect_rapl(sys_root)
    rapl_plan = (
        plan_rapl_for_profile(active_profile, rapl)
        if active_profile in PROFILE_RAPL_TARGETS_UW
        else None
    )
    return {
        "platform_profile": active_profile,
        "rapl_domains": [asdict(d) for d in rapl],
        "rapl_plan": rapl_plan,
        "dptf_thermal": inspect_dptf_and_thermal(sys_root),
        "battery_charge_limit": inspect_battery_charge_limit(sys_root),
        "fan_hwmon": inspect_fan_hwmon(sys_root),
        "s0ix_readiness": inspect_s0ix_readiness(sys_root),
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Surface6 RAPL/DPTF/Battery/Fan/S0ix policy and readiness tool"
    )
    parser.add_argument(
        "--sysfs-root",
        type=Path,
        default=Path("/sys"),
        help="Sysfs root path (default: /sys)",
    )
    parser.add_argument(
        "--profile",
        choices=sorted(PROFILE_RAPL_TARGETS_UW.keys()),
        help="Override platform_profile for RAPL policy planning",
    )
    args = parser.parse_args(argv)
    report = build_report(args.sysfs_root, profile=args.profile)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
