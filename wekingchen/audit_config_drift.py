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

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("report",type=Path)
    p.add_argument("--stock",type=Path,help="optional decompressed original config")
    a=p.parse_args()
    baseline=json.loads((Path(__file__).parent/"abi/pjx110-config-drift.json").read_text())
    result=inspect(parse((a.report/"kernel.config").read_text()),baseline,parse(a.stock.read_text()) if a.stock else None)
    (a.report/"config-drift.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2))
    return int(result["config_drift_gate"]!="PASS")
if __name__=="__main__": raise SystemExit(main())
