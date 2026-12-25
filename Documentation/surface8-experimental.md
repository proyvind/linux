# Surface8 Experimental Compatibility Report

Track `surface8-experimental` evaluates Clang ThinLTO, AutoFDO/Propeller, and the
native GCC baseline on top of verified `surface4-native` commit
`70fb561a446b2d066d1602f69d0fa066941da4db`, using an isolated worktree
(`.surface-worktrees/surface8-experimental`) and separate build directory
(`.surface-worktrees/surface8-build`).

## Host Toolchain Inventory (Measured)

| Component | Status | Observed Version / Path |
| --- | --- | --- |
| `x86_64-linux-gnu-gcc-16` | Present | `16.2.0` (`/usr/lib/ccache/x86_64-linux-gnu-gcc-16`) |
| `gcc` | Present | `15.3.0` (`/usr/lib/ccache/gcc`) |
| `clang` | Present | `Ubuntu clang version 22.1.8 (1ubuntu1)` (`/usr/lib/ccache/clang`) |
| `ccache` | Present | `4.13.6` (`/usr/bin/ccache`) |
| `perf` | Present | `7.3.5` (`/usr/bin/perf`) |
| `ld.lld` | **Missing** | Not installed; network blocked in sandbox |
| `llvm-ar`, `llvm-nm`, `llvm-objcopy`, `llvm-strip`, `llvm-profdata` | **Missing** | Not installed; network blocked in sandbox |
| `create_llvm_prof` | **Missing** | Not installed; network blocked in sandbox |

## Missing External Sources and Licenses

Network access is blocked in the build sandbox and these packages are not in
the local apt cache. Full ThinLTO linking and AutoFDO/Propeller profile-use
builds require:

1. **LLVM `lld` and LLVM binutils** (`ld.lld`, `llvm-ar`, `llvm-nm`,
   `llvm-objcopy`, `llvm-strip`, `llvm-profdata`)
   - Upstream: `https://github.com/llvm/llvm-project` (Ubuntu packages:
     `lld-22`, `llvm-22`)
   - License: `Apache-2.0 WITH LLVM-exception`
2. **Google AutoFDO (`create_llvm_prof`)**
   - Upstream: `https://github.com/google/autofdo`
   - License: `Apache-2.0`

## Kconfig & Toolchain Compatibility Analysis

- **`CONFIG_LTO_CLANG_THIN`** (`arch/Kconfig`): Depends on `HAS_LTO_CLANG`, which
  requires `CC_IS_CLANG && LD_IS_LLD && AS_IS_LLVM`, `$(NM) --help | grep -qi llvm`,
  and `$(AR) --help | grep -qi llvm`. With `CC=clang LLVM_IAS=1` and GNU
  `ld.bfd` 2.47 / GNU `ar` / GNU `nm`, `olddefconfig` correctly gates
  `HAS_LTO_CLANG=n` and falls back to `CONFIG_LTO_NONE=y`.
- **`CONFIG_AUTOFDO_CLANG`** (`arch/Kconfig`, `scripts/Makefile.autofdo`):
  Depends only on `CC_IS_CLANG`. Without `CLANG_AUTOFDO_PROFILE`, Clang 22.1.8
  emits collection-mode flags (`-fdebug-info-for-profiling`,
  `-mllvm -enable-fs-discriminator=true`, `-mllvm -improved-fs-discriminator=true`,
  `-gmlt`). Profile-use optimization is blocked without `create_llvm_prof` and
  `llvm-profdata`.
- **`CONFIG_PROPELLER_CLANG`** (`arch/Kconfig`, `scripts/Makefile.propeller`):
  Depends on `CC_IS_CLANG && CLANG_VERSION >= 190000` and
  `$(cc-option,-fbasic-block-sections=list=/dev/null)`. Without
  `CLANG_PROPELLER_PROFILE_PREFIX`, Clang 22.1.8 emits
  `-fbasic-block-address-map` and `-gmlt`. Profile-use relinking is blocked
  without `create_llvm_prof` and `ld.lld`.
- **`CONFIG_X86_NATIVE_CPU`** (`arch/x86/Kconfig.cpu`, `arch/x86/Makefile`):
  Supported and verified for both GCC 16.2.0 (`-march=native -mno-apx-features=egpr`)
  and Clang 22.1.8 (`-march=native`).

## Measured Reproducible Build Matrix

Run via `scripts/surface8/surface8_matrix.py` (`x86_64_defconfig` +
`surface4_diagnostic.config` + surface8 fragments, `LC_ALL=C`, `ccache`):

| Variant | Status | Kconfig Verified | `init/main.o` (`text`/`data`/`bss`) | `kernel/sched/core.o` (`text`/`data`/`bss`) |
| --- | --- | --- | --- | --- |
| `gcc-native` | `ok` | `CC_IS_GCC=y`, `GCC_VERSION=160200`, `X86_NATIVE_CPU=y`, `LTO_NONE=y` | `11800` / `7489` / `56` | `78244` / `29097` / `768` |
| `clang-native` | `ok` | `CC_IS_CLANG=y`, `CLANG_VERSION=220108`, `AS_IS_LLVM=y`, `LD_IS_BFD=y`, `X86_NATIVE_CPU=y` | `12462` / `7150` / `48` | `74413` / `27193` / `768` |
| `clang-autofdo-propeller-prep` | `ok` | `AUTOFDO_CLANG=y`, `PROPELLER_CLANG=y`, `LTO_NONE=y` (ThinLTO gated) | `12463` / `7150` / `48` | `74382` / `27185` / `768` |
| `clang-thinlto` | `blocked_missing_toolchain` | Missing: `ld.lld`, `llvm-ar`, `llvm-nm` | N/A | N/A |
| `clang-autofdo-profile-use` | `blocked_missing_toolchain` | Missing: `create_llvm_prof`, `llvm-profdata` | N/A | N/A |
| `clang-propeller-profile-use` | `blocked_missing_toolchain` | Missing: `create_llvm_prof`, `ld.lld` | N/A | N/A |

No runtime performance or optimization claims are made for ThinLTO, AutoFDO, or
Propeller because full-kernel LTO linking and profile-guided builds cannot be
executed without the missing external toolchain components listed above.

## Reproducing Locally

```bash
python3 scripts/surface8/surface8_matrix.py \
  --src .surface-worktrees/surface8-experimental \
  --out .surface-worktrees/surface8-build/matrix-run \
  --jobs 4

SURFACE8_MATRIX_REPORT=.surface-worktrees/surface8-build/matrix-run/matrix-report.json \
  python3 -m unittest tools/testing/selftests/surface8/test_surface8_matrix.py -v
```
