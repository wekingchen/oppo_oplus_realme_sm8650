#!/usr/bin/env python3
"""Compare every upstream tracked entry including mode and object ID."""
import subprocess
import sys

def tree(ref):
    raw = subprocess.check_output(["git", "ls-tree", "-r", "-z", ref])
    return dict((path, meta) for meta, path in
                (entry.split(b"\t", 1) for entry in raw.split(b"\0") if entry))

if len(sys.argv) != 3:
    raise SystemExit("usage: check-isolation.py UPSTREAM_REF TARGET_REF")
up, target = map(tree, sys.argv[1:])
errors = [f"upstream entry changed or missing: {p!r}" for p, meta in up.items()
          if target.get(p) != meta]
for p in target.keys() - up.keys():
    if not (p.startswith(b"wekingchen/") or
            (p.startswith(b".github/workflows/wekingchen-") and p.endswith(b".yml"))):
        errors.append(f"unexpected local path: {p!r}")
if errors:
    raise SystemExit("\n".join(errors))
print(f"Isolation PASS: {len(up)} upstream entries unchanged; {len(target)-len(up)} local entries")
