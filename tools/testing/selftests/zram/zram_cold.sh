#!/bin/bash
# SPDX-License-Identifier: GPL-2.0
# Only use a new, disposable zram device. Never touch an existing swap area.
set -euo pipefail
skip() { echo "SKIP $*"; exit 4; }
ctl=/sys/class/zram-control
[[ $EUID == 0 && -r $ctl/hot_add && -w $ctl/hot_remove ]] || skip "need zram-control"
for cmd in dd python3 cmp blkdiscard; do
	command -v "$cmd" >/dev/null || skip "missing $cmd"
done
tmp=$(mktemp -d)
id=
cleanup() {
	rm -rf "$tmp"
	if [[ $id =~ ^[0-9]+$ ]]; then
		echo 1 > "/sys/block/zram$id/reset"
		echo "$id" > "$ctl/hot_remove"
	fi
}
trap cleanup EXIT
id=$(cat "$ctl/hot_add")
[[ $id =~ ^[0-9]+$ ]]
sys=/sys/block/zram$id
dev=/dev/zram$id
[[ -e $sys/cold_pack_seconds ]] || skip "CONFIG_ZRAM_COLD_PACK required"
for ((i=0;i<50;i++)); do
	[[ -b $dev ]] && break
	sleep .1
done
[[ -b $dev && $(cat "$sys/disksize") == 0 ]]
echo zstd > "$sys/comp_algorithm"
echo 65536 > "$sys/disksize"
python3 - "$tmp/in" <<'PY'
import random, sys
r = random.Random(73)
prefix = bytes(r.randrange(256) for _ in range(512))
with open(sys.argv[1], "wb") as f:
    for i in range(16):
        f.write((prefix * 8)[:-1] + bytes([i]))
PY
dd if="$tmp/in" of="$dev" bs=4096 oflag=direct status=none
sleep 5
echo 1 > "$sys/cold_pack_seconds"
for ((i=0;i<20;i++)); do
	read -r groups members reads < "$sys/cold_pack_stat"
	[[ $members == 16 ]] && break
	sleep 1
done
[[ $groups == 1 && $members == 16 ]]
echo 0 > "$sys/cold_pack_seconds"
check() {
	dd if="$dev" of="$tmp/out" bs=4096 count=16 iflag=direct status=none
	cmp "$tmp/in" "$tmp/out"
}
check
dd if=/dev/zero of="$dev" bs=4096 seek=3 count=1 oflag=direct status=none
dd if=/dev/zero of="$tmp/in" bs=4096 seek=3 count=1 conv=notrunc status=none
blkdiscard -o 32768 -l 4096 "$dev"
dd if=/dev/zero of="$tmp/in" bs=4096 seek=8 count=1 conv=notrunc status=none
check
read -r groups members reads < "$sys/cold_pack_stat"
[[ $groups == 1 && $members == 14 && $reads -ge 30 ]]
blkdiscard "$dev"
read -r groups members reads < "$sys/cold_pack_stat"
[[ $groups == 0 && $members == 0 ]]
echo 1 > "$sys/cold_pack_seconds"
echo "PASS zram cold grouping, overwrite, discard and readback"
