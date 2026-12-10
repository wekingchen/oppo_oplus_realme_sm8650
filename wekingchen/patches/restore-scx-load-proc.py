#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Real SCX load event callbacks and vendor proc parent.
Reference: ferstar/realme_GT5pro-AndroidV-common-source
392b985b77b1ce7f9082520be71073d5f09243db, ext.c,
hmbird_sched_proc_main.c and include/trace/hooks/sched.h.
Not a full HMBIRD core or a flashable kernel.
"""
from pathlib import Path
import sys

EDITS = {
    "include/trace/hooks/sched.h": [
        (b"#endif /* _TRACE_HOOK_SCHED_H */",
         b"DECLARE_HOOK(android_vh_hmbird_update_load,\n"
         b"\tTP_PROTO(struct task_struct *p, struct rq *rq, int event, u64 wallclock),\n"
         b"\tTP_ARGS(p, rq, event, wallclock));\n\n"
         b"#endif /* _TRACE_HOOK_SCHED_H */"),
    ],
    "kernel/sched/vendor_hooks.c": [
        (b"EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_hmbird_update_load_enable);\n",
         b"EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_hmbird_update_load_enable);\n"
         b"EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_hmbird_update_load);\n"),
    ],
    "kernel/sched/ext.c": [
        (b"#include <trace/hooks/sched.h>\n",
         b"#include <trace/hooks/sched.h>\n#include <linux/proc_fs.h>\n\n"
         b"/* Event values from the HMBIRD donor; do not renumber. */\n"
         b"enum hmbird_vendor_task_event {\n"
         b"\tHMBIRD_PUT_PREV_TASK = 0,\n"
         b"\tHMBIRD_PICK_NEXT_TASK = 1,\n"
         b"\tHMBIRD_TASK_WAKE = 2,\n"
         b"\tHMBIRD_TASK_MIGRATE = 3,\n"
         b"\tHMBIRD_TASK_UPDATE = 4,\n"
         b"\tHMBIRD_IRQ_UPDATE = 5,\n};\n"),
        (b"EXPORT_SYMBOL_GPL(ext_module_loaded);\n",
         b"EXPORT_SYMBOL_GPL(ext_module_loaded);\n\n"
         b"/* Real proc parent; the vendor module creates its own child entries. */\n"
         b"struct proc_dir_entry *hmbird_dir;\n"
         b"EXPORT_SYMBOL_GPL(hmbird_dir);\n\n"
         b"static int __init hmbird_vendor_proc_init(void)\n{\n"
         b"\thmbird_dir = proc_mkdir(\"hmbird_sched\", NULL);\n"
         b"\tif (!hmbird_dir) {\n"
         b"\t\tpr_err(\"hmbird: failed to create vendor proc parent\\n\");\n"
         b"\t\treturn -ENOMEM;\n\t}\n"
         b"\treturn 0;\n}\n"
         b"subsys_initcall(hmbird_vendor_proc_init);\n"),
        (b"\t//if(task_current(rq, p))\n\t//\tscx_update_task_ravg(p, rq, PUT_PREV_TASK, rq->clock);",
         b"\tif (task_current(rq, p))\n"
         b"\t\ttrace_android_vh_hmbird_update_load(p, rq, HMBIRD_PUT_PREV_TASK, rq->clock);"),
        (b"\t//if(p->scx->flags & SCX_TASK_QUEUED)\n\t//\tscx_update_task_ravg(p, rq, PICK_NEXT_TASK, rq->clock);",
         b"\tif (p->scx->flags & SCX_TASK_QUEUED)\n"
         b"\t\ttrace_android_vh_hmbird_update_load(p, rq, HMBIRD_PICK_NEXT_TASK, rq->clock);"),
        (b"\t//if(p->scx->flags & SCX_TASK_QUEUED)\n\t//\tscx_update_task_ravg(p, rq, PUT_PREV_TASK, rq->clock);",
         b"\tif (p->scx->flags & SCX_TASK_QUEUED)\n"
         b"\t\ttrace_android_vh_hmbird_update_load(p, rq, HMBIRD_PUT_PREV_TASK, rq->clock);"),
        (b"\t//scx_update_task_ravg(curr, rq, TASK_UPDATE, rq->clock);",
         b"\ttrace_android_vh_hmbird_update_load(curr, rq, HMBIRD_TASK_UPDATE, rq->clock);"),
    ],
}

def apply(root):
    changes = {}
    for name, edits in EDITS.items():
        p = root / name
        data = p.read_bytes()
        for old, new in edits:
            if data.count(old) != 1 or new in data:
                raise ValueError(f"{name}: missing/ambiguous anchor or already patched: {old!r}")
            data = data.replace(old, new, 1)
        changes[p] = data
    for p, data in changes.items():
        p.write_bytes(data)
        print(f"ported HMBIRD load/proc path: {p.relative_to(root)}")

if __name__ == "__main__":
    apply(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("."))
