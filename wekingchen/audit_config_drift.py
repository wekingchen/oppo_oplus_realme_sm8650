#!/usr/bin/env python3
"""Pin the entire observed candidate configuration, not just selected options."""
import argparse
import hashlib
import json
import re
from pathlib import Path

def parse(text):
    result={}
    for line in text.splitlines():
        # Kconfig identifiers are case-sensitive, and real drivers use
        # lowercase letters (e.g. SCSI_DC395x). Apply the same identifier
        # grammar to enabled and disabled options; never silently drop one.
        if line.startswith("CONFIG_"):
            m=re.fullmatch(r"(CONFIG_[A-Za-z0-9_]+)=(.*)",line)
            if not m: raise ValueError("malformed config assignment: "+line)
            key,value=m.groups()
        else:
            m=re.fullmatch(r"# (CONFIG_[A-Za-z0-9_]+) is not set",line)
            if not m:
                if line.startswith("# CONFIG_"):
                    raise ValueError("malformed disabled config option: "+line)
                continue
            key,value=m.group(1),"n"
        if key in result: raise ValueError("duplicate option "+key)
        result[key]=value
    if not result: raise ValueError("empty kernel configuration")
    return result

def fingerprint(cfg):
    return hashlib.sha256(json.dumps(cfg,sort_keys=True,separators=(",",":")).encode()).hexdigest()

def inspect(cfg,baseline,stock=None):
    pin=fingerprint(cfg)
    ok=pin==baseline["candidate_normalized_sha256"] and len(cfg)==baseline["candidate_config_entries"]
    result={"config_drift_gate":"PASS" if ok else "BLOCKED","observed_sha256":pin,
            "expected_sha256":baseline["candidate_normalized_sha256"],"entries":len(cfg),
            "stock_comparison_categories":baseline["categories"],
            "stock_scheduler_gate":"BLOCKED","flash_allowed":False}
    if stock is not None:
        if fingerprint(stock)!=baseline["stock_normalized_sha256"]:
            raise ValueError("stock configuration fingerprint mismatch")
        keys=sorted(k for k in cfg.keys()|stock.keys() if cfg.get(k)!=stock.get(k))
        expected=sorted("CONFIG_"+n for a in baseline["categories"].values() for n in a)
        result["differences"]=[{"key":k,"stock":stock.get(k),"candidate":cfg.get(k)} for k in keys]
        if keys!=expected: result["config_drift_gate"]="BLOCKED"
    return result


# Exact delta from the device-confirmed Run26 config. New visible but disabled
# options are also accounted for; no silent fingerprint rebaseline.
FULL_DELTA = {
    "CONFIG_MACVLAN": ("n", "y"),
    "CONFIG_IP6_NF_NAT": ("n", "y"),
    "CONFIG_IP6_NF_TARGET_MASQUERADE": (None, "y"),
    "CONFIG_CFS_BANDWIDTH": ("n", "y"),
    "CONFIG_CGROUP_PIDS": ("n", "y"),
    "CONFIG_MACVTAP": (None, "n"),
    "CONFIG_IP6_NF_TARGET_NPT": (None, "n"),
}
FULL_SHA256 = "0e09c1f2b64afa502a1801e81e682ecac0d9cd154ac6fa74e12692e58471fd09"

def inspect_delta(cfg, baseline, stock, delta, expected_sha, profile):
    original = dict(cfg)
    errors = []
    for key, (before, after) in delta.items():
        actual = cfg.get(key)
        if actual != after:
            errors.append({"key": key, "expected": after, "actual": actual})
        if before is None:
            original.pop(key, None)
        else:
            original[key] = before
    result = inspect(original, baseline, stock)
    reconstructed = result["observed_sha256"]
    ok = (result["config_drift_gate"] == "PASS" and not errors
          and fingerprint(cfg) == expected_sha
          and len(cfg) == baseline["candidate_config_entries"] + sum(b is None for b, a in delta.values()))
    result.update({
        "config_drift_gate": "PASS" if ok else "BLOCKED",
        "profile": profile,
        "observed_sha256": fingerprint(cfg),
        "expected_sha256": expected_sha,
        "entries": len(cfg),
        "reconstructed_run26_sha256": reconstructed,
        "planned_delta": [{"key": k, "before": b, "after": a}
                          for k, (b, a) in delta.items()],
        "delta_errors": errors,
        "stock_scheduler_gate": "BLOCKED",
        "temporary_boot_allowed": False,
        "flash_allowed": False,
    })
    return result

NETWORK_DELTA = {k:v for k,v in FULL_DELTA.items()
                 if k not in ("CONFIG_CFS_BANDWIDTH", "CONFIG_CGROUP_PIDS")}
NETWORK_SHA256 = "8576b8038642c1b76e1fb6418ba153965833ee1e7360a2b49c262bcee2c3bfcb"

def inspect_full(cfg, baseline, stock=None):
    return inspect_delta(cfg, baseline, stock, FULL_DELTA, FULL_SHA256,
                         "droidspaces-full-experiment")

def inspect_network(cfg, baseline, stock=None):
    return inspect_delta(cfg, baseline, stock, NETWORK_DELTA, NETWORK_SHA256,
                         "droidspaces-network-experiment")

CPU_DELTA = {**NETWORK_DELTA, "CONFIG_CFS_BANDWIDTH": ("n", "y")}
CPU_SHA256 = "d24892cbbf172753d6c6836511147b958d9bd5184f19c902294628f4e60b5f58"

def inspect_cpu(cfg, baseline, stock=None):
    return inspect_delta(cfg, baseline, stock, CPU_DELTA, CPU_SHA256,
                         "droidspaces-cpu-sidecar-experiment")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("report",type=Path)
    p.add_argument("--stock",type=Path,help="optional decompressed original config")
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--droidspaces-full",action="store_true")
    mode.add_argument("--droidspaces-network",action="store_true")
    mode.add_argument("--droidspaces-cpu",action="store_true")
    a=p.parse_args()
    baseline=json.loads((Path(__file__).parent/"abi/pjx110-config-drift.json").read_text())
    check = (inspect_cpu if a.droidspaces_cpu else inspect_network if a.droidspaces_network
             else inspect_full if a.droidspaces_full else inspect)
    result=check(parse((a.report/"kernel.config").read_text()),baseline,parse(a.stock.read_text()) if a.stock else None)
    (a.report/"config-drift.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2))
    return int(result["config_drift_gate"]!="PASS")
if __name__=="__main__": raise SystemExit(main())
