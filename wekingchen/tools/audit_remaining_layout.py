#!/usr/bin/env python3
"""Independent offline readiness report; does not change kernel build gates."""
import argparse
import hashlib
import json
from pathlib import Path
from stock_btf_report import extract, report
import stock_btf_report

BASELINE = Path(__file__).resolve().parents[1] / "abi/pjx110-remaining-layout.json"

def inspect(data, baseline, require_stock=False):
    types, digest = extract(data)
    if require_stock and digest != baseline["stock_btf_sha256"]:
        raise ValueError("input is not the pinned PJX110 stock BTF")
    previous = stock_btf_report.STRUCTS
    try:
        stock_btf_report.STRUCTS = tuple(e["struct"] for e in baseline["structures"])
        found = report(types, digest)["structs"]
    finally:
        stock_btf_report.STRUCTS = previous
    results = []
    for e in baseline["structures"]:
        variants = found.get(e["struct"], [])
        sizes = [v["bytes"] for v in variants]
        actual = hashlib.sha256(json.dumps(variants, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        results.append({**e, "actual_sizes": sizes, "actual_sha256": actual,
                        "match": sizes == [e["bytes"]] and actual == e["sha256"]})
    return {"btf_sha256": digest, "direct_layout_gate": "PASS" if all(r["match"] for r in results) else "BLOCKED",
            "checks": results, "runtime_gate": "BLOCKED", "flash_allowed": False}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("--stock", action="store_true", help="require exact stock BTF identity")
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    try:
        r = inspect(a.input.read_bytes(), json.loads(BASELINE.read_text()), a.stock)
    except (ValueError, OSError, IndexError, KeyError) as e:
        p.exit(2, f"Invalid BTF evidence: {e}\n")
    s = json.dumps(r, indent=2) + "\n"
    if a.output:
        a.output.write_text(s)
    print(s, end="")
    return int(r["direct_layout_gate"] != "PASS")

if __name__ == "__main__":
    raise SystemExit(main())
