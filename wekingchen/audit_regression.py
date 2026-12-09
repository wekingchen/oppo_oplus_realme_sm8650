#!/usr/bin/env python3
"""Compare complete export fingerprints, excluding only explicitly planned additions."""
import argparse
import hashlib
import json
from pathlib import Path

def inspect(symvers, baseline):
    records = {}
    for line in symvers.read_text().splitlines():
        fields = line.split()
        if len(fields) < 4 or fields[2] != "vmlinux":
            raise ValueError(f"unexpected symvers record: {line!r}")
        name = fields[1]
        if name in records:
            raise ValueError(f"duplicate export: {name}")
        int(fields[0], 16)
        records[name] = "\t".join(fields)
    planned = set(baseline["planned_new_exports"])
    original = sorted(set(records) - planned)
    digest = hashlib.sha256("".join(records[n] + "\n" for n in original).encode()).hexdigest()
    missing = sorted(planned - set(records))
    expected_crcs = baseline.get("planned_expected_crcs", {})
    if not set(expected_crcs) <= planned:
        raise ValueError("expected CRC names must be planned exports")
    mismatches = {n: {"expected": crc, "actual": records[n].split()[0] if n in records else None}
                  for n, crc in expected_crcs.items()
                  if n not in records or int(records[n].split()[0], 16) != int(crc, 16)}
    stable = len(original) == baseline["reference_count"] and digest == baseline["reference_sha256"]
    return {
        "regression_gate": "PASS" if stable and not missing and not mismatches else "BLOCKED",
        "reference_run": baseline["reference_run"],
        "reference_count": baseline["reference_count"],
        "observed_nonplanned_count": len(original),
        "reference_sha256": baseline["reference_sha256"],
        "observed_nonplanned_sha256": digest,
        "unchanged_nonplanned_exports": stable,
        "missing_planned_exports": missing,
        "planned_crc_mismatches": mismatches,
        "observed_planned_exports": {n: records[n] for n in sorted(planned & records.keys())},
        "scope": "Complete existing export fingerprint and planned additions; no runtime or structure-layout proof",
        "flash_allowed": False,
    }

def main():
    p = argparse.ArgumentParser()
    p.add_argument("report", type=Path)
    args = p.parse_args()
    baseline = json.loads((Path(__file__).parent / "abi/current-regression.json").read_text())
    result = inspect(args.report / "vmlinux.symvers", baseline)
    payload = json.dumps(result, indent=2)
    (args.report / "abi-regression.json").write_text(payload + "\n")
    print(payload)
    return int(result["regression_gate"] != "PASS")

if __name__ == "__main__":
    raise SystemExit(main())
