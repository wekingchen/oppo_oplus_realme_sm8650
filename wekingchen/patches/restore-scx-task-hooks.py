#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Experimental SCX task lifecycle hooks; not a full HMBIRD scheduler port.
Reference: ferstar/realme_GT5pro-AndroidV-common-source@392b985b77b1ce7f9082520be71073d5f09243db
kernel/sched/ext.c and include/trace/hooks/sched.h.
The existing SLIM scheduler remains in place. Do not flash.
"""
from pathlib import Path
import sys

EDITS = {
    "include/trace/hooks/sched.h": [
        (b"#endif /* _TRACE_HOOK_SCHED_H */",
         b"DECLARE_HOOK(android_vh_hmbird_init_task,\n"
         b"\tTP_PROTO(struct task_struct *p),\n\tTP_ARGS(p));\n\n"
         b"DECLARE_HOOK(android_vh_scx_select_cpu_dfl,\n"
         b"\tTP_PROTO(struct task_struct *p, s32 *cpu),\n\tTP_ARGS(p, cpu));\n\n"
         b"#endif /* _TRACE_HOOK_SCHED_H */"),
    ],
    "kernel/sched/vendor_hooks.c": [
        (b"EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_tick_nohz_idle_stop_tick);\n",
         b"EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_tick_nohz_idle_stop_tick);\n"
         b"EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_hmbird_init_task);\n"
         b"EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_scx_select_cpu_dfl);\n"),
    ],
    "kernel/sched/ext.c": [
        (b"#define SCX_OP_IDX(op)",
         b"#include <trace/hooks/sched.h>\n\n#define SCX_OP_IDX(op)"),
        (b"static s32 scx_select_cpu_dfl(struct task_struct *p, s32 prev_cpu, u64 wake_flags)\n{\n\ts32 cpu;",
         b"static s32 scx_select_cpu_dfl(struct task_struct *p, s32 prev_cpu, u64 wake_flags)\n{\n\ts32 cpu = -1;"),
        (b"\t\tscx_ops_error(\"built-in idle tracking is disabled\");\n\t\treturn prev_cpu;\n\t}\n",
         b"\t\tscx_ops_error(\"built-in idle tracking is disabled\");\n\t\treturn prev_cpu;\n\t}\n\n"
         b"\ttrace_android_vh_scx_select_cpu_dfl(p, &cpu);\n"
         b"\tif (ops_cpu_valid(cpu) && cpu_active(cpu) &&\n"
         b"\t    cpumask_test_cpu(cpu, p->cpus_ptr)) {\n"
         b"\t\tp->scx->flags |= SCX_TASK_ENQ_LOCAL;\n\t\treturn cpu;\n\t}\n"),
        (b"\t//scx_sched_init_task(p);\n",
         b"\ttrace_android_vh_hmbird_init_task(p);\n"),
        (b"bool task_on_scx(struct task_struct *p)\n",
         b"/* Query actual class, not a future policy transition. Caller holds rq lock. */\n"
         b"bool task_is_scx(struct task_struct *p)\n{\n"
         b"\treturn p->sched_class == &ext_sched_class;\n}\n"
         b"EXPORT_SYMBOL_GPL(task_is_scx);\n\n"
         b"bool task_on_scx(struct task_struct *p)\n"),
    ],
    "kernel/sched/ext.h": [
        (b"bool task_on_scx(struct task_struct *p);",
         b"bool task_is_scx(struct task_struct *p);\nbool task_on_scx(struct task_struct *p);"),
    ],
}
MARKERS = (b"android_vh_hmbird_init_task", b"android_vh_scx_select_cpu_dfl", b"task_is_scx(")

def apply(root):
    changes = {}
    for name, edits in EDITS.items():
        p = root / name
        data = p.read_bytes()
        if any(m in data for m in MARKERS):
            raise ValueError(f"{name}: expected unmodified SCX task lifecycle")
        for old, new in edits:
            if data.count(old) != 1:
                raise ValueError(f"{name}: missing or ambiguous exact anchor {old!r}")
            data = data.replace(old, new, 1)
        changes[p] = data
    for p, data in changes.items():
        p.write_bytes(data)
        print(f"ported experimental SCX task hook: {p.relative_to(root)}")

if __name__ == "__main__":
    apply(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("."))
