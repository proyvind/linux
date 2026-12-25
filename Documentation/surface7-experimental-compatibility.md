# Surface7-Experimental Compatibility & Benchmark Methodology Report

- **Track**: `surface7-experimental` (independent isolated track)
- **Base**: `surface4-native` commit `70fb561a446b2d066d1602f69d0fa066941da4db` (Linux `7.4.0`)
- **Target Release**: `7.4.0-070407-surface7`
- **Policy**: No live swap changes, no live power changes, no install, no reboot.

## 1. External Source & License Gate (BORE Scheduler)

- **Status**: **BLOCKED (Network Isolated Sandbox)**
- **Missing External Source**:
  - Upstream BORE scheduler patch series for Linux 7.4 (`https://github.com/firelzrd/bore-scheduler`, e.g., `patches/stable/linux-7.4-bore/` or CachyOS `0001-bore-cachy.patch`)
  - Upstream `LICENSE` / SPDX `GPL-2.0` header verification from the fetched source
- **Verification Evidence**: `curl -sS --max-time 3 https://github.com` failed in sandbox (`network_enforced: true`, `Could not connect to server`). No BORE source or patch exists in `.surface-worktrees/surface4-native` or `/home/proyvind/src/surface-7.4/native-surface3/linux`.
- **Action Taken**: Per source-verification policy, unverified external code was **not** fabricated or integrated. Only locally verifiable configuration and compatibility analysis are committed.
- **Local 7.4.0 EEVDF Compatibility Analysis**:
  - Base kernel uses EEVDF in `kernel/sched/fair.c` (`pick_eevdf()`, `place_entity()`, `update_curr()`) with `kernel/sched/features.h` (`PLACE_LAG`, `RUN_TO_PARITY`, `PREEMPT_SHORT`) and `CONFIG_PREEMPT_LAZY=y`, `CONFIG_PREEMPT_DYNAMIC=y`, `CONFIG_HZ_1000=y`.
  - When network access is available, BORE must be matched specifically to Linux `7.4.0` EEVDF `sched_entity` / `update_curr()` / `place_entity()` signatures and verified for clean application against `70fb561a446b2d066d1602f69d0fa066941da4db` (none of the 5 preserved `surface4-native` driver patches touch `kernel/sched/`).

## 2. ZRAM Multi-Compression (`ZRAM_MULTI_COMP`)

- **Local Finding**: The base `.config` enabled `CONFIG_ZRAM=m`, `CONFIG_ZRAM_TRACK_ENTRY_ACTIME=y`, and `CONFIG_ZRAM_MULTI_COMP=y`, **but** left `CONFIG_ZRAM_BACKEND_LZ4`, `CONFIG_ZRAM_BACKEND_LZ4HC`, and `CONFIG_ZRAM_BACKEND_ZSTD` disabled, triggering `CONFIG_ZRAM_BACKEND_FORCE_LZO=y` (only `lzo`/`lzo-rle` available).
- **Fix in `arch/x86/configs/surface7_experimental.config`**:
  - Enable `CONFIG_ZRAM_BACKEND_LZ4=y`, `CONFIG_ZRAM_BACKEND_LZ4HC=y`, `CONFIG_ZRAM_BACKEND_ZSTD=y`, and `CONFIG_ZRAM_BACKEND_LZO=y` alongside `CONFIG_ZRAM_MULTI_COMP=y` and `CONFIG_ZRAM_TRACK_ENTRY_ACTIME=y`.
- **Benchmark Methodology**:
  - Defined in `zram_bench/HOST_BENCHMARK_DESIGN.md`: isolated temporary `/dev/zramN` device (`zram0`/`zram1`/`/dev/dm-1` read-only), randomized per-trial algorithm order (`lz4`, `lz4hc`, `zstd`, `lzo-rle`), deterministic SHA-256 round-trip integrity verification, and guaranteed `finally` cleanup.
  - No live swap activation performed in this track.

## 3. NVMe Power Profiles

- **Local Kernel Surface**: `drivers/nvme/host/core.c` exposes `nvme_core.default_ps_max_latency_us` (default `100000` us) for APST power-state transitions; `drivers/nvme/host/Kconfig` provides `CONFIG_NVME_HWMON`.
- **Benchmark & Inspection Methodology**:
  - Read-only telemetry via `surface-nvme-aer-inspect.py` (compares `default_ps_max_latency_us` profiles such as `0`, `10000`, `100000` against PCIe AER counters and NVMe block queue stats without mutating live power states).

## 4. iGPU Responsiveness (`i915`)

- **Local Kernel Surface**: `drivers/gpu/drm/i915/Kconfig.profile` defines `CONFIG_DRM_I915_PREEMPT_TIMEOUT=640`, `CONFIG_DRM_I915_MAX_REQUEST_BUSYWAIT=8000`, and `CONFIG_DRM_I915_TIMESLICE_DURATION=1`.
- **Benchmark & Inspection Methodology**:
  - Read-only telemetry via `surface-i915-power-inspect.py` sampling `rc6_residency_ms`, `rps_cur_freq_mhz`, PSR status, and `intel-rapl` package energy without mutating live GPU or power settings.
