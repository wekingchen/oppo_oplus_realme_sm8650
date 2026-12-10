#!/usr/bin/env python3
"""Verify full partition collection against device hashes and old boot corpus.
Identical bytes are one provider; different same-name variants are explicit
blockers, never silently substituted. No raw module data is published.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path
from collections import defaultdict

PREFIXES={"vendor_dlkm","system_dlkm"}
def norm(name):
    return name.removesuffix(".ko").replace("-","_")
def manifest(text):
    entries={}
    for line in text.splitlines():
        if not line.strip(): continue
        m=re.fullmatch(r"([0-9a-f]{64})  ?/?(vendor_dlkm|system_dlkm)/lib/modules/((?:[A-Za-z0-9_.+-]+/)*[A-Za-z0-9_.+-]+\.ko)",line.strip())
        if not m: raise ValueError("unexpected device manifest line")
        h,part,name=m.groups()
        if any(c in (".","..") for c in name.split("/")):
            raise ValueError("unsafe relative module path")
        rel=f"{part}/{name}"
        if rel in entries: raise ValueError("duplicate device manifest path")
        entries[rel]=h
    if not entries or {p.split("/")[0] for p in entries}!=PREFIXES:
        raise ValueError("both partitions required")
    return entries
def inventory(root,boot=None):
    if (root/"model.txt").read_text().strip()!="PJX110" or (root/"kernelrelease.txt").read_text().strip()!="6.1.157-android14-11-o-g00d81d97d759":
        raise ValueError("wrong device or kernel release")
    expected=manifest((root/"device-sha256.txt").read_text())
    actual={}
    for part in sorted(PREFIXES):
        for f in sorted((root/part).rglob("*.ko")):
            rel=f.relative_to(root).as_posix()
            actual[rel]=hashlib.sha256(f.read_bytes()).hexdigest()
    mismatches=sorted(k for k in expected.keys()|actual.keys() if expected.get(k)!=actual.get(k))
    variants=defaultdict(set)
    for p,h in actual.items():
        variants[norm(Path(p).name)].add(h)
    if boot is not None:
        for p in boot.rglob("*.ko"):
            variants[norm(p.name)].add(hashlib.sha256(p.read_bytes()).hexdigest())
    loaded={norm(x.strip()) for x in (root/"loaded-names.txt").read_text().splitlines() if x.strip()}
    missing=sorted(loaded-variants.keys())
    conflicts=sorted(k for k,v in variants.items() if len(v)>1)
    # File names alone are not proof of loaded module identity; CRC audit
    # must use actual verified bytes and a resolved load-set thereafter.
    ok=not (mismatches or missing or conflicts) and boot is not None and bool(loaded)
    return {"inventory_gate":"PASS" if ok else "BLOCKED","partition_files_expected":len(expected),
            "partition_files_observed":len(actual),"partition_hash_mismatches":mismatches,
            "loaded_names":len(loaded),"missing_loaded_names":missing,"same_name_distinct_bytes":conflicts,
            "boot_corpus_supplied":boot is not None,
            "unique_module_names":len(variants),"flash_allowed":False}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("collection",type=Path)
    p.add_argument("--boot-corpus",type=Path)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    r=inventory(a.collection,a.boot_corpus)
    a.output.write_text(json.dumps(r,indent=2)+"\n")
    print(json.dumps(r,indent=2))
    return int(r["inventory_gate"]!="PASS")
if __name__=="__main__": raise SystemExit(main())
