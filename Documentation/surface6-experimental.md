# Surface6-Experimental Compatibility Report and Build Guide

## Track Metadata
- **Branch**: `surface6-experimental`
- **Base commit**: `70fb561a446b2d066d1602f69d0fa066941da4db` (from `.surface-worktrees/surface4-native`, read-only)
- **Workspace**: `.surface-worktrees/surface6-experimental`
- **Build directory**: `.surface-worktrees/surface6-build`
- **Target hardware reference**: Microsoft Surface Laptop 3 (`Surface_Laptop_3_1867:1868`, ACPI `MSHW0114`, Intel Ice Lake, `7.4.0-070403-surface3` diagnostics in `Termisk.json` and `PC10-test.jsonl`)

## Network-Blocked External Sources (Not Integrated)
External network access is blocked in this sandbox (`network_enforced: true`; `curl` to `raw.githubusercontent.com:443` failed with connection error). Because external sources and licenses could not be fetched and verified, no unverified out-of-tree patches or undocumented EC commands were integrated. Exact missing external sources:
1. `https://github.com/linux-surface/linux-surface` (out-of-tree SAM battery charge-limit / `surface_battery` threshold patches and license verification)
2. `https://github.com/linux-surface/surface-control` (userspace SAM control / battery limit specification and license verification)
3. `https://github.com/intel/thermal_daemon` (Surface-specific DPTF XML thermal profiles, if any beyond distro package)

## Compatibility & Applicability Matrix

| Area | Kernel / Hardware Status | Policy & Safety Decision |
| --- | --- | --- |
| **RAPL MSR/MMIO profile integration** | `intel_rapl_msr` (`intel-rapl:0`: PL1=25W, PL2=61W, PL4=117W) and `processor_thermal_rapl` (`intel-rapl-mmio:0`: matching PL1/PL2/PL4) + `surface_platform_profile` are present in tree (`Termisk.json`). | `CONFIG_POWERCAP=y`, `CONFIG_INTEL_RAPL=m`, `CONFIG_PROC_THERMAL_MMIO_RAPL=m`, `CONFIG_SURFACE_PLATFORM_PROFILE=m`. Userspace policy (`tools/power/surface6/surface6_policy.py`) maps `platform_profile` to clamped PL1/PL2 ceilings (`<= fw_max_uw`, `<= PL4`), never overriding `thermald` or thermal trips. |
| **DPTF applicability** | Applicable and active on SL3 (`INT3400 Thermal`, `SEN1`, `SEN2`, `SEN5`, `SEN9`, `B0D4`, `dptf_power`, `thermald` active, `TCC Offset=10`). `dptf_power.c` already includes the `Surface_Laptop_3_1867:1868` `INT3407:TPWR` `0x82` `_SAN._DSM` fix. | `CONFIG_ACPI_DPTF=y`, `CONFIG_DPTF_POWER=m`, `CONFIG_INT340X_THERMAL=m`, `CONFIG_X86_PKG_TEMP_THERMAL=m`, `CONFIG_INTEL_POWERCLAMP=m`, `CONFIG_THERMAL_GOV_USER_SPACE=y`. All critical/hot/passive trips and TCC offset are preserved. |
| **Battery charge limit** | `drivers/power/supply/surface_battery.c` exposes `ssam_bat_get_sta`, `ssam_bat_get_bix`, `ssam_bat_get_bst`, `ssam_bat_set_btp`; no `charge_control_end_threshold` or documented SAM charge-limit write command exists in the local tree. | **No undocumented EC writes.** `surface6_policy.py` inspects `charge_control_end_threshold` read-only and reports `unsupported_without_verified_sam_spec` when absent. |
| **Fan hwmon** | `drivers/hwmon/surface_fan.c` and `drivers/hwmon/surface_temp.c` are in-tree (GPL-2.0+). `surface_aggregator_registry.c` binds `ssam_node_fan_speed` on SL5/SL6/SL7/SP9/SLS1/SLS2, but **not** on `ssam_node_group_sl3` (`MSHW0114`). | `CONFIG_SENSORS_SURFACE_FAN=m` and `CONFIG_SENSORS_SURFACE_TEMP=m` enabled and compile-verified. `ssam_node_group_sl3` left unmodified (no unverified SAM fan probing on SL3). |
| **S0ix** | `PC10-test.jsonl` showed `PC10: 0.0%` (`C3_ACPI: 35.488%`, `hpet: HPET dysfunctional in PC10. Force disabled.`, `tsc` active). | `CONFIG_INTEL_PMC_CORE=m` (with `INTEL_VSEC`, `INTEL_PMT_CLASS`, `INTEL_PMT_TELEMETRY`), `CONFIG_PM_SLEEP_DEBUG=y`, `CONFIG_PCIEASPM=y`, `CONFIG_SURFACE_GPE=m` enabled for `pmc_core` (`slp_s0_residency_usec`, `ltr_show`) and S0ix blocker inspection via `surface6_policy.py`. |

## Verification (Local, No Install / No Reboot)
- Kconfig merge + `olddefconfig` -> `7.4.0-070406-surface6`.
- Compiled with `ccache x86_64-linux-gnu-gcc-16`:
  - `drivers/hwmon/surface_fan.o`
  - `drivers/hwmon/surface_temp.o`
  - `drivers/platform/surface/surface_platform_profile.o`
  - `drivers/power/supply/surface_battery.o`
  - `drivers/acpi/dptf/dptf_power.o`
  - `drivers/thermal/intel/int340x_thermal/processor_thermal_rapl.o`
  - `drivers/powercap/intel_rapl_msr.o`
  - `drivers/platform/x86/intel/pmc/core.o`
- Offline unit tests: `python3 -m unittest discover -s tools/power/surface6 -p 'test_*.py' -v` (5/5 tests passed).
