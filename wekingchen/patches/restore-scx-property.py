#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Restore stock slot 4 and move existing SLIM property reads to SCX entity.
Keep old SLIM property bit interpretation separate from HMBIRD top_task_prop.
No new scheduling policy or vendor callback activation in this stage.
"""
from pathlib import Path
import sys

EDITS = {
    "include/linux/sched.h": [
        (b"\tANDROID_KABI_USE(4, unsigned long sched_prop);",
         b"\tANDROID_KABI_RESERVE(4);"),
        (b"static inline long sched_prop_get_deadline_dsq_id(struct task_struct *p)\n"
         b"{\n\treturn (p->sched_prop & SCHED_PROP_DEADLINE_MASK) - 1;\n}",
         b"/* SCX storage follows stock BTF; keep the SLIM helper contract. */\n"
         b"static inline unsigned long pjx110_scx_sched_prop(struct task_struct *p)\n"
         b"{\n\tstruct sched_ext_entity *scx = READ_ONCE(p->scx);\n"
         b"\n\treturn scx ? READ_ONCE(scx->sched_prop) : 0;\n}\n\n"
         b"static inline long sched_prop_get_deadline_dsq_id(struct task_struct *p)\n"
         b"{\n\treturn (long)(pjx110_scx_sched_prop(p) & SCHED_PROP_DEADLINE_MASK) - 1;\n}"),
        (b"\treturn (p->sched_prop & SCHED_PROP_TOP_THREAD_MASK) >> SCHED_PROP_TOP_THREAD_SHIFT;",
         b"\treturn (pjx110_scx_sched_prop(p) & SCHED_PROP_TOP_THREAD_MASK) >> SCHED_PROP_TOP_THREAD_SHIFT;"),
    ],
    "kernel/sched/ext.c": [
        (b"\tp->sched_prop = 0;",
         b"\tp->scx->sched_prop = 0;\n\tp->scx->top_task_prop = 0;"),
    ],
    "kernel/sched/debug.c": [
        (b'\tSEQ_printf(m, "p->sched_prop:0x%lx\\n", p->sched_prop);',
         b'\tSEQ_printf(m, "p->sched_prop:0x%lx\\n", pjx110_scx_sched_prop(p));'),
    ],
}

def apply(root):
    changes = {}
    for name, edits in EDITS.items():
        p=root/name
        data=p.read_bytes()
        for old,new in edits:
            if data.count(old)!=1:
                raise ValueError(f"{name}: missing/ambiguous exact anchor: {old!r}")
            data=data.replace(old,new,1)
        changes[p]=data
    for p,data in changes.items():
        p.write_bytes(data)
        print(f"moved SLIM property storage: {p.relative_to(root)}")

if __name__=="__main__":
    apply(Path(sys.argv[1]) if len(sys.argv)>1 else Path("."))
