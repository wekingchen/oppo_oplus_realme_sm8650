#!/usr/bin/env python3
"""Compare complete export fingerprints, excluding only explicitly planned additions."""
import argparse
import hashlib
import json
from pathlib import Path

# Exactly the four GPL exports declared in pinned drivers/net/macvlan.c.
# Their CRCs are observed, not overwritten; all preexisting records remain pinned.
NETWORK_EXPORTS = ("macvlan_common_setup", "macvlan_common_newlink",
                   "macvlan_dellink", "macvlan_link_register")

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
    planned_metadata = baseline.get("planned_expected_metadata", {})
    if not set(planned_metadata) <= planned:
        raise ValueError("expected metadata names must be planned exports")
    metadata_mismatches = {n: {"expected": m, "actual": records[n].split()[2:] if n in records else None}
                           for n, m in planned_metadata.items()
                           if n not in records or records[n].split()[2:] != m}
    stable = len(original) == baseline["reference_count"] and digest == baseline["reference_sha256"]
    return {
        "regression_gate": "PASS" if stable and not missing and not mismatches and not metadata_mismatches else "BLOCKED",
        "reference_run": baseline["reference_run"],
        "reference_count": baseline["reference_count"],
        "observed_nonplanned_count": len(original),
        "reference_sha256": baseline["reference_sha256"],
        "observed_nonplanned_sha256": digest,
        "unchanged_nonplanned_exports": stable,
        "missing_planned_exports": missing,
        "planned_crc_mismatches": mismatches,
        "planned_metadata_mismatches": metadata_mismatches,
        "observed_planned_exports": {n: records[n] for n in sorted(planned & records.keys())},
        "scope": "Complete existing export fingerprint and planned additions; no runtime or structure-layout proof",
        "flash_allowed": False,
    }

def network_baseline(baseline):
    if baseline["planned_new_exports"] or baseline.get("planned_expected_crcs"):
        raise ValueError("unexpected preexisting planned exports")
    return {**baseline, "planned_new_exports": list(NETWORK_EXPORTS),
            "planned_expected_metadata": {n: ["vmlinux", "EXPORT_SYMBOL_GPL"]
                                          for n in NETWORK_EXPORTS}}

# Real CRCs observed for the two PID static keys in failed full-feature Run27.
# Their introduction is deliberate; no existing export is excluded.
PID_EXPORTS = {"pids_cgrp_subsys_enabled_key": "0xe60a5e8d",
               "pids_cgrp_subsys_on_dfl_key": "0x70c2c7ea"}

def full_baseline(baseline):
    base = network_baseline(baseline)
    base["planned_new_exports"] += list(PID_EXPORTS)
    base["planned_expected_crcs"] = dict(PID_EXPORTS)
    base["planned_expected_metadata"].update(
        {n: ["vmlinux", "EXPORT_SYMBOL_GPL"] for n in PID_EXPORTS})
    return base

def main():
    p = argparse.ArgumentParser()
    p.add_argument("report", type=Path)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--droidspaces-network", action="store_true")
    mode.add_argument("--droidspaces-full", action="store_true")
    args = p.parse_args()
    baseline = json.loads((Path(__file__).parent / "abi/current-regression.json").read_text())
    if args.droidspaces_full:
        baseline = full_baseline(baseline)
    elif args.droidspaces_network:
        baseline = network_baseline(baseline)
    result = inspect(args.report / "vmlinux.symvers", baseline)
    payload = json.dumps(result, indent=2)
    (args.report / "abi-regression.json").write_text(payload + "\n")
    print(payload)
    return int(result["regression_gate"] != "PASS")

if __name__ == "__main__":
    raise SystemExit(main())
