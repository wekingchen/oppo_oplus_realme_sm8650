#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Restore the real idle tick hook (OnePlus SM8650 6.1.118).
Reference: OnePlusOSS/android_kernel_oneplus_sm8650
e39bf7032e38c547d588372a11a5dd55eb714860.
Exact unique anchors, no fuzz, no CRC overrides.
"""
from pathlib import Path
import sys

HOOK = b"android_vh_tick_nohz_idle_stop_tick"
EDITS = {
    "include/trace/hooks/sched.h": (
        b"#endif /* _TRACE_HOOK_SCHED_H */",
        b"DECLARE_HOOK(android_vh_tick_nohz_idle_stop_tick,\n"
        b"\tTP_PROTO(void *unused),\n\tTP_ARGS(unused));\n\n"
        b"#endif /* _TRACE_HOOK_SCHED_H */",
    ),
    "kernel/sched/vendor_hooks.c": (
        b"#include <trace/hooks/sched.h>\n",
        b"#include <trace/hooks/sched.h>\n"
        b"EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_tick_nohz_idle_stop_tick);\n",
    ),
    "kernel/time/tick-sched.c": (
        b"void tick_nohz_idle_stop_tick(void)\n{\n"
        b"\t__tick_nohz_idle_stop_tick(this_cpu_ptr(&tick_cpu_sched));",
        b"void tick_nohz_idle_stop_tick(void)\n{\n"
        b"\ttrace_android_vh_tick_nohz_idle_stop_tick(NULL);\n\n"
        b"\t__tick_nohz_idle_stop_tick(this_cpu_ptr(&tick_cpu_sched));",
    ),
}

def apply(root):
    changes = {}
    for name, (old, new) in EDITS.items():
        p = root / name
        data = p.read_bytes()
        if HOOK in data or data.count(old) != 1:
            raise ValueError(f"{name}: hook already present or exact anchor missing/ambiguous")
        changes[p] = data.replace(old, new, 1)
    # Validate every file before writing anything.
    for p, data in changes.items():
        p.write_bytes(data)
        print(f"restored idle-tick hook: {p.relative_to(root)}")

if __name__ == "__main__":
    apply(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("."))
