#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Offline identity evidence for a future temporary-boot test. Never flashes,
packs a boot image, calls adb/fastboot, or authorizes a candidate."""
import argparse
import hashlib
import json
import re
from pathlib import Path

RELEASE = "6.1.157-android14-11-o-g00d81d97d759"
MARKER = re.compile(r"ace3pro-[0-9a-f]{12}-(?:[0-9]+-[0-9]+|local-[0-9a-f]{12})")
FIRMWARE = "16.0.5.1301"

def macro_string(header, name):
    matches = re.findall(r'^\s*#define\s+' + re.escape(name) +
                         r'\s+("(?:[^"\\]|\\.)*")\s*$', Path(header).read_text(), re.M)
    if len(matches) != 1:
        raise ValueError("missing or ambiguous generated macro: " + name)
    value = json.loads(matches[0])
    if not value or any(ord(c) < 32 or ord(c) > 126 for c in value):
        raise ValueError("invalid generated macro: " + name)
    return value

def banner_offset(system_map):
    symbols = {}
    for line in Path(system_map).read_text().splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[2] in ("_text", "linux_banner"):
            address, kind, name = parts
            if name in symbols or kind.lower() in ("w", "v", "u"):
                raise ValueError("ambiguous or weak final symbol: " + name)
            symbols[name] = int(address, 16)
    if set(symbols) != {"_text", "linux_banner"}:
        raise ValueError("missing final image symbols")
    return symbols["linux_banner"] - symbols["_text"]

def identity(image, host, compile_header, version_header, system_map):
    if not MARKER.fullmatch(host):
        raise ValueError("invalid unique build host")
    data = Path(image).read_bytes()
    if len(data) < 64 or data[56:60] != b"ARM\x64":
        raise ValueError("expected raw ARM64 Image")
    user = macro_string(compile_header, "LINUX_COMPILE_BY")
    actual_host = macro_string(compile_header, "LINUX_COMPILE_HOST")
    compiler = macro_string(compile_header, "LINUX_COMPILER")
    version = macro_string(version_header, "UTS_VERSION")
    if user != "ace3pro" or actual_host != host or not re.match(r"^#[0-9]+ ", version):
        raise ValueError("generated identity mismatch or temporary UTS_VERSION")
    banner = f"Linux version {RELEASE} ({user}@{host}) ({compiler}) {version}"
    encoded = banner.encode("ascii") + b"\n\0"
    offset = banner_offset(system_map)
    if offset < 64 or offset + len(encoded) > len(data) or data[offset:offset+len(encoded)] != encoded:
        raise ValueError("final linked linux_banner does not match generated build identity")
    return {"schema": 1, "kernelrelease": RELEASE, "build_host": host,
            "proc_version": banner, "image_sha256": hashlib.sha256(data).hexdigest(),
            "image_bytes": len(data), "linux_banner_image_offset": offset,
            "flash_allowed": False, "temporary_boot_allowed": False, "scope": "identity only"}

def validate_snapshot(s):
    if s.get("boot_completed") != "1" or s.get("slot") not in ("_a", "_b"):
        raise ValueError("Android boot not complete or slot unknown")
    if s.get("release") != RELEASE:
        raise ValueError("unexpected kernel release")
    if not isinstance(s.get("firmware"), str) or not re.search(
            r"(?<![0-9])" + re.escape(FIRMWARE) + r"(?![0-9])", s["firmware"]):
        raise ValueError("unexpected firmware")
    if not isinstance(s.get("proc_version"), str) or not s["proc_version"].startswith(
            "Linux version " + RELEASE + " ("):
        raise ValueError("invalid /proc/version")

def verify_trial(meta, baseline, trial, restored):
    if (meta.get("schema") != 1 or meta.get("kernelrelease") != RELEASE or
        not MARKER.fullmatch(meta.get("build_host", "")) or
        not re.fullmatch(r"[0-9a-f]{64}", meta.get("image_sha256", ""))):
        raise ValueError("invalid build identity metadata")
    expected = meta.get("proc_version", "")
    marker = "(ace3pro@" + meta["build_host"] + ")"
    if not expected.startswith("Linux version " + RELEASE + " " + marker + " "):
        raise ValueError("manifest banner inconsistent")
    for s in (baseline, trial, restored):
        validate_snapshot(s)
        if (s["slot"], s["firmware"]) != (baseline["slot"], baseline["firmware"]):
            raise ValueError("slot or firmware changed")
    if marker in baseline["proc_version"] or baseline["proc_version"] == expected:
        raise ValueError("candidate already running at baseline")
    if trial["proc_version"] != expected:
        raise ValueError("candidate identity not observed; fastboot OKAY is insufficient")
    if restored["proc_version"] != baseline["proc_version"]:
        raise ValueError("baseline kernel identity not restored")
    return {"identity_gate": "PASS", "slot": baseline["slot"],
            "build_host": meta["build_host"],
            "scope": "observed candidate and return to baseline; not proof of partition integrity, APatch, hardware or scheduler correctness",
            "flash_allowed": False}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("manifest")
    b.add_argument("image", type=Path)
    b.add_argument("host")
    b.add_argument("output", type=Path)
    b.add_argument("--compile-header", type=Path, required=True)
    b.add_argument("--version-header", type=Path, required=True)
    b.add_argument("--system-map", type=Path, required=True)
    v = sub.add_parser("verify")
    for name in ("manifest", "baseline", "trial", "restored"):
        v.add_argument(name, type=Path)
    a = p.parse_args()
    try:
        if a.cmd == "manifest":
            result = identity(a.image, a.host, a.compile_header, a.version_header, a.system_map)
            a.output.write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
        else:
            result = verify_trial(*(json.loads(getattr(a,n).read_text(encoding="utf-8"))
                                    for n in ("manifest", "baseline", "trial", "restored")))
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, TypeError, KeyError) as exc:
        p.exit(1, f"BLOCKED: {exc}\n")

if __name__ == "__main__":
    main()
