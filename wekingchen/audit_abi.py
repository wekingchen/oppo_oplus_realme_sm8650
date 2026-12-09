#!/usr/bin/env python3
"""Targeted PJX110 ABI gate, not proof of full vendor compatibility."""
import argparse
import json
from pathlib import Path

def inspect(report, baseline):
    cfg = {}
    for line in (report / "kernel.config").read_text().splitlines():
        if line.startswith("CONFIG_") and "=" in line:
            key, value = line.split("=", 1)
            cfg[key] = value
    sym = {}
    for line in (report / "vmlinux.symvers").read_text().splitlines():
        fields = line.split()
        if len(fields) >= 4 and fields[2] == "vmlinux":
            key, crc = fields[1], int(fields[0], 16)
            if key in sym:
                raise ValueError(f"duplicate kernel export {key}")
            sym[key] = crc
    release = (report / "kernelrelease.txt").read_text().strip()
    config_issues = {k: {"expected": v, "actual": cfg.get(k, "n")}
                     for k, v in baseline["config"].items() if cfg.get(k, "n") != v}
    missing, mismatched = {}, {}
    for module, symbols in baseline["modules"].items():
        for name, expected in symbols.items():
            if name not in sym:
                missing.setdefault(module, {})[name] = expected
            elif sym[name] != int(expected, 16):
                mismatched.setdefault(module, {})[name] = {"expected": expected, "actual": f"0x{sym[name]:08x}"}
    duplicate = "test_task_ux" in sym
    symbol_ok = not (missing or mismatched or duplicate or release != baseline["kernelrelease"])
    config_ok = not config_issues
    passed = symbol_ok and config_ok
    return {"targeted_gate": "PASS" if passed else "BLOCKED",
            "symbol_gate": "PASS" if symbol_ok else "BLOCKED",
            "config_gate": "PASS" if config_ok else "BLOCKED",
            "expected_symbol_count": sum(len(s) for s in baseline["modules"].values()),
            "matched_symbol_count": sum(len(s) for s in baseline["modules"].values()) - sum(map(len,missing.values())) - sum(map(len,mismatched.values())),
            "flash_allowed": False,
            "scope": "targeted known gaps only; full vendor module/structure/runtime checks still required",
            "expected_release": baseline["kernelrelease"], "actual_release": release,
            "config_issues": config_issues, "missing": missing, "crc_mismatches": mismatched,
            "duplicate_test_task_ux": duplicate}

def main():
    p = argparse.ArgumentParser()
    p.add_argument("report", type=Path)
    p.add_argument("--strict", action="store_true")
    args = p.parse_args()
    baseline = json.loads((Path(__file__).parent / "abi" / "pjx110-157.json").read_text())
    result = inspect(args.report, baseline)
    payload = json.dumps(result, indent=2)
    (args.report / "abi-targeted.json").write_text(payload + "\n")
    print(payload)
    return int(args.strict and result["targeted_gate"] != "PASS")

if __name__ == "__main__":
    raise SystemExit(main())
