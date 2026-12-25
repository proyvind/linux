# surface5-experimental: SAM RTC EC & Read-Only Telemetry Compatibility Report

## Base & Workspace Isolation
- Base commit (read-only): `70fb561a446b2d066d1602f69d0fa066941da4db` (`surface4-native`)
- Exclusive workspace: `.surface-worktrees/surface5-experimental` (branch `surface5-experimental`)
- Separate build directory: `.surface-worktrees/surface5-build`
- Base `.surface-worktrees/surface4-native` was never modified.

## External Source & Provenance Verification Status
Network access is blocked in the execution sandbox (`network_enforced: true`; TCP/443 to `github.com` fails with `Could not connect to server`).

Exact missing external sources that could not be fetched or verified for upstream provenance and license:
1. `https://github.com/linux-surface/linux-surface`
2. `https://github.com/Steefzar/linux-cachyos-surface-latest`

Because upstream provenance, license compatibility, and documented SAM RTC EC command IDs/payloads could not be verified from these sources, **no SAM RTC EC clock-touch or undocumented EC commands were implemented**.

## Locally Verified Existing SAM Implementation
In `include/linux/surface_aggregator/serial_hub.h` and `drivers/platform/surface/aggregator/controller.c`:
- `SSAM_SSH_TC_SAM = 0x01` (`Generic system functionality, real-time clock.`)
- Documented/implemented `SSAM_SSH_TC_SAM` command IDs in local tree:
  - `0x0b`, `0x0c`: `SSAM_EVENT_REGISTRY` enable/disable
  - `0x13`: `ssam_ssh_get_firmware_version`
  - `0x15`: `ssam_ssh_notif_display_off`
  - `0x16`: `ssam_ssh_notif_display_on`
  - `0x33`: `ssam_ssh_notif_d0_exit`
  - `0x34`: `ssam_ssh_notif_d0_entry`
- No SAM RTC `get_time`, `set_time`, or clock-touch command exists in the local kernel tree.

## Locally Implemented & Verified Work
- Added read-only SSAM controller telemetry sysfs attributes under `/sys/bus/serial/devices/<dev>/sam/` in `drivers/platform/surface/aggregator/core.c` (zero EC commands issued):
  - `controller_state`
  - `ssh_power_profile`
  - `ssh_buffer_size`
  - `screen_on_sleep_idle_timeout`
  - `screen_off_sleep_idle_timeout`
  - `d3_closes_handle`
  - `wakeup_irq`
  - `wakeup_enabled`
- Documented ABI in `Documentation/ABI/testing/sysfs-bus-serial-surface_aggregator`.
- Added selftest in `tools/testing/selftests/surface_aggregator/sam_telemetry_test.c`.
