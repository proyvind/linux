# Surface4-Native Diagnostic Kernel Build

This branch (`surface4-native`) is based on commit `7a8d8a310ce3bd029a8ae08153578992ded64f47`
(`configs (based on Ubuntu-unstable-7.4.0-3.3)`).

## Preserved Source Patches

Five source patches are applied on top of the base commit (no additional driver
fixes beyond these five):

1. `drivers/acpi/dptf/dptf_power.c` -- ignore Surface Laptop 3 `_SAN._DSM` `0x82` event.
2. `drivers/net/wireless/intel/iwlwifi/mvm/sta.c` -- use `kvzalloc`/`kvfree_rcu`/`kvfree` for `baid_data`.
3. `drivers/pci/pcie/portdrv.c` -- use `pcie_aer_is_native()` in `get_port_device_capability()`.
4. `drivers/power/supply/surface_battery.c` -- avoid redundant SAM timeout retries on concurrent reads.
5. `sound/hda/core/intel-sdw-acpi.c` -- build legacy master-count mask after validating `count`.

## Portable Diagnostic Kconfig Fragment

`arch/x86/configs/surface4_diagnostic.config` enables diagnostic-only options on
top of a base kernel configuration:

- `CONFIG_LOCALVERSION="-070404-surface4"` (`CONFIG_LOCALVERSION_AUTO` unset)
- `CONFIG_X86_NATIVE_CPU=y`
- `CONFIG_DEBUG_KERNEL=y`, `CONFIG_KFENCE=y`, `CONFIG_RCU_TRACE=y`
- `CONFIG_ZRAM=m`, `CONFIG_ZRAM_TRACK_ENTRY_ACTIME=y`, `CONFIG_ZRAM_MULTI_COMP=y`
- `CONFIG_NETCONSOLE=m`, `CONFIG_NETCONSOLE_DYNAMIC=y`, `CONFIG_CONFIGFS_FS=y`
- `CONFIG_KEXEC_FILE=y`, `CONFIG_CRASH_DUMP=y`
- `CONFIG_PSTORE=y`, `CONFIG_PSTORE_COMPRESS=y`, `CONFIG_PSTORE_CONSOLE=y`,
  `CONFIG_PSTORE_PMSG=y`, `CONFIG_PSTORE_FTRACE=y`, `CONFIG_PSTORE_RAM=y`,
  `CONFIG_EFI_VARS_PSTORE=m`

## Reproducible Build Steps

Set `SRC` to the checked-out `surface4-native` kernel tree, `OUT` to an
out-of-tree build directory, and `BASE_CONFIG` to your base `.config` (for
example, a distribution kernel config or `x86_64_defconfig`):

```bash
export LC_ALL=C
unset KCONFIG_CONFIG KBUILD_OUTPUT KBUILD_EXTMOD LOCALVERSION MAKEFLAGS       KCFLAGS KCPPFLAGS CROSS_COMPILE ARCH RUSTFLAGS

mkdir -p "$OUT"
cp "$BASE_CONFIG" "$OUT/.config"

"$SRC/scripts/kconfig/merge_config.sh" -m -O "$OUT"     "$OUT/.config" "$SRC/arch/x86/configs/surface4_diagnostic.config"

CC_BIN="ccache x86_64-linux-gnu-gcc-16" # or "ccache gcc"
make -C "$SRC" O="$OUT" CC="$CC_BIN" HOSTCC="$CC_BIN" LOCALVERSION= olddefconfig
make -C "$SRC" O="$OUT" CC="$CC_BIN" HOSTCC="$CC_BIN" LOCALVERSION= -j"$(nproc)" bzImage modules
```

### Staging Package Output (No Install / No Reboot)

```bash
REL="$(make -s --no-print-directory -C "$SRC" O="$OUT" LOCALVERSION= kernelrelease | tail -1)"
PKG="$(mktemp -d)"
make -C "$SRC" O="$OUT" INSTALL_MOD_PATH="$PKG" INSTALL_MOD_STRIP=1 modules_install
rm -f "$PKG/lib/modules/$REL/build" "$PKG/lib/modules/$REL/source"
depmod -b "$PKG" "$REL"
install -Dm644 "$OUT/arch/x86/boot/bzImage" "$PKG/boot/vmlinuz-$REL"
install -m644 "$OUT/.config" "$PKG/boot/config-$REL"
install -m600 "$OUT/System.map" "$PKG/boot/System.map-$REL"
(cd "$PKG" && find boot lib -type f -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS && sha256sum --quiet -c SHA256SUMS)
```
