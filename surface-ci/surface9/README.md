# Surface9 Zstd and ZRAM for Linux 7.4

Nine non-merge commits from Surface9 through 2047314dc78d9285fa3213fe07e50884ca377a6b. The local merge 8e2d7d0c1 adds no separate changes. Replaying the series on a048d6cf4c0878c65e699250e896a54a86a13064 reproduces tree 2bb7fd65cfcdba236f84277da9d790e1e2a8d832.

In a clean Linux checkout of the Ubuntu mainline revision used by surface-ci/build.sh (7a8d8a310ce3bd029a8ae08153578992ded64f47), run:

    git switch -c surface9-zstd
    git am /absolute/path/to/surface-ci/surface9/zstd-wide.mbox

Review arch/x86/configs/surface9_gcc_r2.config before merging it into the target configuration. This series is opt-in and leaves the Surface2 build unchanged.

The no-dictionary fast and double-fast matchers support eligible blocks through 128 KiB with bounded 4 KiB FPU sections. The new wide path passed 720 userspace scalar/SIMD comparisons. Kernel FPU handling was simulated. A full kernel build, boot and live ZRAM validation of the wide extension are pending.
