#!/bin/bash
set -euo pipefail
export LC_ALL=C DEBIAN_FRONTEND=noninteractive
ci=$PWD
exec > >(tee "$ci/build.log") 2>&1
rev=7a8d8a310ce3bd029a8ae08153578992ded64f47
base=7.4.0-070400-generic
version=7.4.0-070400.202612202132
rel=7.4.0-070401-surface1
url=https://kernel.ubuntu.com/mainline/v7.4
repo=https://git.launchpad.net/~ubuntu-kernel-test/ubuntu/+source/linux/+git/mainline-crack
apt-get update -qq
apt-get install -y --no-install-recommends ca-certificates git curl build-essential flex bison bc libelf-dev libssl-dev libdw-dev libcap-dev pahole zstd kmod python3 python3-dev pkg-config rsync cpio xz-utils dwarves patch openssl
if apt-cache show gcc-16 >/dev/null 2>&1; then apt-get install -y gcc-16; export CC=gcc-16; else export CC=gcc; fi
"$CC" --version
pahole --version
mkdir -p /build "$ci/dist"
cd /build
fetch(){ curl -fsSL --retry 3 --connect-timeout 20 --max-time 300 "$1" -o "$2"; }
fetch "$url/" index
grep -F "$rev" index
grep -F "$version" index | head -3
git init -q linux
git -C linux remote add origin "$repo"
for ref in refs/tags/cod/mainline/v7.4 refs/heads/cod/mainline/v7.4 "$rev"; do
 if git -C linux fetch --depth=1 --no-tags origin "$ref" && [[ $(git -C linux rev-parse 'FETCH_HEAD^{commit}') == "$rev" ]]; then
  git -C linux checkout -q --detach "$rev"
  break
 fi
done
test "$(git -C linux rev-parse HEAD)" = "$rev"
for pkg in linux-modules linux-image-unsigned linux-headers; do
 file=${pkg}-${base}_${version}_amd64.deb
 fetch "$url/amd64/$file" "$file"
 test "$(dpkg-deb -f "$file" Version)" = "$version"
 dpkg-deb -x "$file" extracted
 if test -s "extracted/boot/config-$base"; then
  cp "extracted/boot/config-$base" ubuntu.config; break
 elif test -s "extracted/usr/src/linux-headers-$base/.config"; then
  cp "extracted/usr/src/linux-headers-$base/.config" ubuntu.config; break
 fi
done
test -s ubuntu.config
sha256sum *.deb ubuntu.config > "$ci/dist/inputs.txt"
rm -rf extracted ./*.deb
cd linux
git show -s --format='%H %s' HEAD
git show HEAD:sound/hda/core/intel-sdw-acpi.c > ../ubuntu-sdw.c
echo "3cd659ed3c56a9e12b0dbbb57023bc84fa0aebc5a76d80495d38b363d32126b7  ../ubuntu-sdw.c" |sha256sum -c -
for p in "$ci"/0001-soundwire.patch "$ci"/fixes/*.patch; do
 patch -p1 --batch --fuzz=0 <"$p"
done
git diff --check
test "$(git diff --name-only|wc -l)" -eq 4
git diff > "$ci/dist/changes.diff"
mkdir -p ../module ../pci/pcie
cp sound/hda/core/intel-sdw-acpi.c ../module/
cp drivers/power/supply/surface_battery.c drivers/acpi/dptf/dptf_power.c ../
cp drivers/pci/pcie/portdrv.c ../pci/pcie/
(cd ..; python3 "$ci/test.py"; python3 "$ci/fixes/test.py")
mkdir -p ../out
cp ../ubuntu.config ../out/.config
cat debian/certs/*-all.pem > debian/canonical-certs.pem
cat debian/revoked-certs/*-all.pem > debian/canonical-revoked-certs.pem
for c in debian/canonical*.pem; do openssl crl2pkcs7 -nocrl -certfile "$c" -out /dev/null; done
export KBUILD_BUILD_USER=surface-ci KBUILD_BUILD_HOST=github
kmake(){ make O=/build/out CC="$CC" HOSTCC="$CC" LOCALVERSION= "$@"; }
scripts/config --file ../out/.config --set-str LOCALVERSION '-070401-surface1' -d LOCALVERSION_AUTO -e MODULE_SIG_ALL -e MODULE_SIG_SHA512
kmake olddefconfig
test "$(kmake -s --no-print-directory kernelrelease|tail -1)" = "$rel"
for f in PCIE_DPC PCIEAER CRASH_DUMP KEXEC_FILE DEBUG_INFO_BTF DEBUG_INFO_BTF_MODULES MODULE_SIG_ALL EFI_STUB; do
 grep -qx "CONFIG_$f=y" ../out/.config || { echo "Missing $f"; exit 1; }
done
scripts/diffconfig ../ubuntu.config ../out/.config | tee "$ci/dist/config.diff"
df -h .
jobs=$(nproc)
if (( jobs > 6 )); then jobs=6; fi
kmake -j"$jobs" bzImage modules > "$ci/compile.log" 2>&1 || { tail -100 "$ci/compile.log"; exit 1; }
test -s ../out/drivers/pci/pcie/portdrv.o
stage=/build/pkg
kmake -j"$jobs" INSTALL_MOD_PATH="$stage" INSTALL_MOD_STRIP=1 modules_install > "$ci/modules.log" 2>&1 || { tail -80 "$ci/modules.log"; exit 1; }
rm -f "$stage/lib/modules/$rel/build" "$stage/lib/modules/$rel/source"
depmod -b "$stage" "$rel"
for n in surface_battery dptf_power snd_intel_sdw_acpi surface_aggregator surface_charger nvme dm_crypt i915; do
 test -n "$(modinfo -b "$stage" -k "$rel" -F signer "$n")"
done
install -Dm644 ../out/arch/x86/boot/bzImage "$stage/boot/vmlinuz-$rel"
install -m644 ../out/.config "$stage/boot/config-$rel"
install -m600 ../out/System.map "$stage/boot/System.map-$rel"
test -z "$(find "$stage" -type l -print -quit)"
test -z "$(find "$stage" -iname '*.pem' -print -quit)"
printf '%s\n' "ubuntu=$rev" "patch_commit=$GITHUB_SHA" "run=$GITHUB_RUN_ID" "attempt=$GITHUB_RUN_ATTEMPT" "release=$rel" >> "$ci/dist/inputs.txt"
tar --owner=0 --group=0 -C "$stage" -cf - boot lib | zstd -T2 -5 -o "$ci/dist/$rel.tar.zst"
cd "$ci/dist"
sha256sum *.tar.zst inputs.txt changes.diff config.diff | tee SHA256SUMS
