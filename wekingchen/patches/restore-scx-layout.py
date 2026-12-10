#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""PJX110 SCX direct stock BTF layout adaptation, not scheduling policy.
Source: PJX110_16.0.5.1301(CN01) stock BTF SHA256
0046d06e8dca121f4daabb67f073db89175b7c7c334975c74924000689f7944d.
Only match the observed structures. Do not activate new vendor callbacks
or claim that zero-initialized fields implement HMBIRD queue semantics.
"""
from pathlib import Path
import sys

EDITS = {
    "include/linux/sched/ext.h": [
        (b"\tstruct llist_node\tfree_node;\n\tstruct rcu_head\t\trcu;\n};",
         b"\tstruct llist_node\tfree_node;\n\tstruct rcu_head\t\trcu;\n"
         b"\tu64\t\t\tlast_consume_at;\n\tbool\t\t\tis_timeout;\n};"),
        (b"\tstruct task_struct\t*task;\n\tstruct scx_sched_task_stats sts;\n};",
         b"\tstruct task_struct\t*task;\n"
         b"\tunsigned long\t\tsched_prop;\n\tunsigned long\t\ttop_task_prop;\n"
         b"\tstruct scx_sched_task_stats sts;\n"
         b"\tunsigned long\t\trunning_at;\n\tint\t\t\tgdsq_idx;\n"
         b"\tint\t\t\tdsq_sync_ux;\n};"),
    ],
    "kernel/sched/ext.c": [
        (b"p->scx = kmalloc(sizeof(struct sched_ext_entity), GFP_KERNEL);",
         b"p->scx = kzalloc(sizeof(struct sched_ext_entity), GFP_KERNEL);"),
    ],
}

def apply(root):
    changes = {}
    for name, edits in EDITS.items():
        p = root/name
        data = p.read_bytes()
        for old,new in edits:
            if data.count(old)!=1 or new in data:
                raise ValueError(f"{name}: missing/ambiguous anchor or already patched: {old!r}")
            data=data.replace(old,new,1)
        changes[p]=data
    for p,data in changes.items():
        p.write_bytes(data)
        print(f"restored stock SCX structure declaration: {p.relative_to(root)}")

if __name__=="__main__":
    apply(Path(sys.argv[1]) if len(sys.argv)>1 else Path("."))
