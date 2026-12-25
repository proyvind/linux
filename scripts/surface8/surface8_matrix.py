#!/usr/bin/env python3
"""Reproducible build matrix and toolchain verifier for surface8-experimental."""

import argparse
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path


EXTERNAL_SOURCES = {
    "lld_llvm_binutils": {
        "binaries": ["ld.lld", "llvm-ar", "llvm-nm", "llvm-objcopy", "llvm-strip", "llvm-profdata"],
        "upstream": "https://github.com/llvm/llvm-project",
        "ubuntu_packages": ["lld-22", "llvm-22"],
        "license": "Apache-2.0 WITH LLVM-exception",
    },
    "autofdo_create_llvm_prof": {
        "binaries": ["create_llvm_prof"],
        "upstream": "https://github.com/google/autofdo",
        "ubuntu_packages": [],
        "license": "Apache-2.0",
    },
}

UNSET_ENV_VARS = [
    "KCONFIG_CONFIG",
    "KBUILD_OUTPUT",
    "KBUILD_EXTMOD",
    "LOCALVERSION",
    "MAKEFLAGS",
    "KCFLAGS",
    "KCPPFLAGS",
    "CROSS_COMPILE",
    "ARCH",
    "RUSTFLAGS",
]

REPRESENTATIVE_OBJS = ["init/main.o", "kernel/sched/core.o"]


def sanitized_env():
    """Return a deterministic environment matching surface4-native build conventions."""
    env = os.environ.copy()
    for key in UNSET_ENV_VARS:
        env.pop(key, None)
    env["PATH"] = "/usr/lib/ccache:/usr/sbin:/usr/bin:/sbin:/bin"
    env["LC_ALL"] = "C"
    env["KBUILD_BUILD_TIMESTAMP"] = "1970-01-01 00:00:00 UTC"
    env["KBUILD_BUILD_USER"] = "surface8"
    env["KBUILD_BUILD_HOST"] = "surface-dev"
    return env


def run_cmd(cmd, env, cwd=None):
    """Run a command and return (returncode, stdout, stderr, elapsed_sec)."""
    t0 = time.monotonic()
    proc = subprocess.run(cmd, env=env, cwd=cwd, text=True, capture_output=True)
    return proc.returncode, proc.stdout, proc.stderr, round(time.monotonic() - t0, 3)


def probe_tool(name, env, version_arg="--version"):
    """Probe a single executable in PATH and capture its first version line."""
    path = shutil.which(name, path=env["PATH"])
    if not path:
        return {"present": False, "path": None, "version": None}
    rc, out, err, _ = run_cmd([path, version_arg], env)
    ver = (out or err).splitlines()[0].strip() if (rc == 0 and (out or err)) else None
    return {"present": True, "path": path, "version": ver}


def probe_toolchain(env):
    """Probe GCC, Clang, LLVM, AutoFDO/Propeller, perf, and ccache availability."""
    tools = {
        "gcc_16": probe_tool("x86_64-linux-gnu-gcc-16", env),
        "gcc": probe_tool("gcc", env),
        "clang": probe_tool("clang", env),
        "ld.lld": probe_tool("ld.lld", env),
        "llvm-ar": probe_tool("llvm-ar", env),
        "llvm-nm": probe_tool("llvm-nm", env),
        "llvm-objcopy": probe_tool("llvm-objcopy", env),
        "llvm-strip": probe_tool("llvm-strip", env),
        "llvm-profdata": probe_tool("llvm-profdata", env),
        "create_llvm_prof": probe_tool("create_llvm_prof", env),
        "perf": probe_tool("perf", env),
        "ccache": probe_tool("ccache", env),
    }
    thinlto_missing = [b for b in ["ld.lld", "llvm-ar", "llvm-nm"] if not tools[b]["present"]]
    autofdo_missing = [b for b in ["create_llvm_prof", "llvm-profdata"] if not tools[b]["present"]]
    propeller_missing = [b for b in ["create_llvm_prof", "ld.lld"] if not tools[b]["present"]]
    capabilities = {
        "gcc_native_baseline": tools["gcc_16"]["present"] or tools["gcc"]["present"],
        "clang_native_no_lto": tools["clang"]["present"],
        "clang_thinlto": tools["clang"]["present"] and not thinlto_missing,
        "clang_autofdo_prep": tools["clang"]["present"],
        "clang_autofdo_profile_use": tools["clang"]["present"] and not autofdo_missing,
        "clang_propeller_prep": tools["clang"]["present"],
        "clang_propeller_profile_use": tools["clang"]["present"] and not propeller_missing,
    }
    return {
        "tools": tools,
        "capabilities": capabilities,
        "missing": {
            "clang_thinlto": thinlto_missing,
            "clang_autofdo_profile_use": autofdo_missing,
            "clang_propeller_profile_use": propeller_missing,
        },
        "external_sources": EXTERNAL_SOURCES,
    }


def parse_size(obj_path, env):
    """Return text/data/bss/dec sizes for an ELF object file."""
    rc, out, _, _ = run_cmd(["size", str(obj_path)], env)
    if rc != 0:
        return None
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    if len(lines) < 2:
        return None
    cols = lines[1].split()
    return {"text": int(cols[0]), "data": int(cols[1]), "bss": int(cols[2]), "dec": int(cols[3])}


def sha256_file(path):
    """Compute SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def read_config_symbols(config_path, prefixes):
    """Read matching CONFIG_* lines from a .config file."""
    found = {}
    with open(config_path, "r", encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                k, v = line.split("=", 1)
                if any(k.startswith(p) for p in prefixes):
                    found[k] = v
    return found


def run_variant(name, src_dir, out_dir, make_args, fragments, expected_flags, jobs, env):
    """Configure and build representative objects for one matrix variant."""
    v_out = out_dir / name
    v_out.mkdir(parents=True, exist_ok=True)
    kmake_base = ["nice", "-n", "15", "ionice", "-c2", "-n7", "make", "-C", str(src_dir), f"O={v_out}", "LOCALVERSION="] + make_args

    rc, _, err, t_def = run_cmd(kmake_base + ["defconfig"], env)
    if rc != 0:
        return {"name": name, "status": "failed_defconfig", "stderr": err}

    merge_cmd = [str(src_dir / "scripts/kconfig/merge_config.sh"), "-m", "-O", str(v_out), str(v_out / ".config")] + [str(f) for f in fragments]
    rc, _, err, _ = run_cmd(merge_cmd, env)
    if rc != 0:
        return {"name": name, "status": "failed_merge_config", "stderr": err}

    rc, _, err, t_old = run_cmd(kmake_base + ["olddefconfig"], env)
    if rc != 0:
        return {"name": name, "status": "failed_olddefconfig", "stderr": err}

    rc, _, err, t_build = run_cmd(kmake_base + [f"-j{jobs}"] + REPRESENTATIVE_OBJS, env)
    if rc != 0:
        return {"name": name, "status": "failed_build", "stderr": err}

    symbols = read_config_symbols(
        v_out / ".config",
        ["CONFIG_CC_IS_", "CONFIG_GCC_VERSION", "CONFIG_CLANG_VERSION", "CONFIG_LD_IS_", "CONFIG_LD_VERSION", "CONFIG_AS_IS_", "CONFIG_X86_NATIVE_CPU", "CONFIG_HAS_LTO_CLANG", "CONFIG_LTO_", "CONFIG_AUTOFDO_CLANG", "CONFIG_PROPELLER_CLANG", "CONFIG_LOCALVERSION"],
    )

    cmd_file = v_out / "init/.main.o.cmd"
    cmd_text = cmd_file.read_text(encoding="utf-8", errors="replace")
    verified_flags = {flg: (flg in cmd_text) for flg in expected_flags}

    objs = {}
    for obj in REPRESENTATIVE_OBJS:
        obj_p = v_out / obj
        objs[obj] = {"size": parse_size(obj_p, env), "sha256": sha256_file(obj_p)}

    return {
        "name": name,
        "status": "ok",
        "timings_sec": {"defconfig": t_def, "olddefconfig": t_old, "build_objs": t_build},
        "kconfig": symbols,
        "verified_flags": verified_flags,
        "objects": objs,
    }


def main():
    parser = argparse.ArgumentParser(description="surface8 reproducible build matrix & toolchain verifier")
    parser.add_argument("--src", required=True, help="Path to surface8-experimental kernel tree")
    parser.add_argument("--out", required=False, help="Path to separate surface8 build directory")
    parser.add_argument("--jobs", type=int, default=4, help="Parallel make jobs")
    parser.add_argument("--probe-only", action="store_true", help="Only probe toolchain and report JSON")
    args = parser.parse_args()

    src_dir = Path(args.src).resolve()
    env = sanitized_env()
    probe = probe_toolchain(env)

    if args.probe_only:
        print(json.dumps(probe, indent=2, sort_keys=True))
        return 0

    if not args.out:
        print("--out is required unless --probe-only is set", file=sys.stderr)
        return 2
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    lock_path = out_dir / ".build.lock"
    with open(lock_path, "w", encoding="utf-8") as lock_fh:
        try:
            fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(f"STOPP: Another surface8 build writer holds {lock_path}", file=sys.stderr)
            return 1

        diag_cfg = src_dir / "arch/x86/configs/surface4_diagnostic.config"
        gcc_cfg = src_dir / "arch/x86/configs/surface8_gcc_native.config"
        clang_cfg = src_dir / "arch/x86/configs/surface8_clang_thinlto.config"
        gcc_bin = "ccache x86_64-linux-gnu-gcc-16" if probe["tools"]["gcc_16"]["present"] else "ccache gcc"

        variants = [
            run_variant(
                "gcc-native",
                src_dir,
                out_dir,
                [f"CC={gcc_bin}", f"HOSTCC={gcc_bin}"],
                [diag_cfg, gcc_cfg],
                ["-march=native", "-O2"],
                args.jobs,
                env,
            ),
            run_variant(
                "clang-native",
                src_dir,
                out_dir,
                ["CC=ccache clang", "HOSTCC=ccache clang", "LLVM_IAS=1"],
                [diag_cfg],
                ["-march=native", "-O2"],
                args.jobs,
                env,
            ),
            run_variant(
                "clang-autofdo-propeller-prep",
                src_dir,
                out_dir,
                ["CC=ccache clang", "HOSTCC=ccache clang", "LLVM_IAS=1"],
                [diag_cfg, clang_cfg],
                ["-march=native", "-fdebug-info-for-profiling", "-enable-fs-discriminator=true", "-improved-fs-discriminator=true", "-gmlt", "-fbasic-block-address-map"],
                args.jobs,
                env,
            ),
        ]

        for blocked_name, cap_key, miss_key in [
            ("clang-thinlto", "clang_thinlto", "clang_thinlto"),
            ("clang-autofdo-profile-use", "clang_autofdo_profile_use", "clang_autofdo_profile_use"),
            ("clang-propeller-profile-use", "clang_propeller_profile_use", "clang_propeller_profile_use"),
        ]:
            if not probe["capabilities"][cap_key]:
                variants.append({
                    "name": blocked_name,
                    "status": "blocked_missing_toolchain",
                    "missing_binaries": probe["missing"][miss_key],
                })

        report = {"probe": probe, "variants": variants}
        report_path = out_dir / "matrix-report.json"
        report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"Wrote {report_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
