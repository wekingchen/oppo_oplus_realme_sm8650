#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Experimental vendor SCX state bridge; preserves the internal static key.
Reference: ferstar/realme_GT5pro-AndroidV-common-source@392b985b77b1ce7f9082520be71073d5f09243db
State ABI and module-owned readiness cross-checked against PJX110 vendor ELF.
Not an HMBIRD core implementation. Not flashable.
"""
from pathlib import Path
import sys

EDITS = {
    "include/trace/hooks/sched.h": [
        (b"#endif /* _TRACE_HOOK_SCHED_H */",
         b"DECLARE_HOOK(android_vh_hmbird_update_load_enable,\n"
         b"\tTP_PROTO(bool enable),\n\tTP_ARGS(enable));\n\n"
         b"#endif /* _TRACE_HOOK_SCHED_H */"),
    ],
    "kernel/sched/vendor_hooks.c": [
        (b"EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_hmbird_init_task);\n",
         b"EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_hmbird_init_task);\n"
         b"EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_hmbird_update_load_enable);\n"),
    ],
    "kernel/sched/ext.h": [
        (b"DECLARE_STATIC_KEY_FALSE(__scx_ops_enabled);",
         b"DECLARE_STATIC_KEY_FALSE(scx_internal_ops_key);\n"
         b"extern atomic_t __scx_ops_enabled;\n"
         b"extern atomic_t non_ext_task;\nextern atomic_t ext_module_loaded;"),
        (b"static_branch_unlikely(&__scx_ops_enabled)",
         b"static_branch_unlikely(&scx_internal_ops_key)"),
    ],
    "kernel/sched/ext.c": [
        (b"DEFINE_STATIC_KEY_FALSE(__scx_ops_enabled);",
         b"DEFINE_STATIC_KEY_FALSE(scx_internal_ops_key);\n\n"
         b"/* Vendor-facing 32-bit objects; never alias the internal jump label. */\n"
         b"atomic_t __scx_ops_enabled = ATOMIC_INIT(0);\n"
         b"EXPORT_SYMBOL_GPL(__scx_ops_enabled);\n"
         b"atomic_t non_ext_task = ATOMIC_INIT(1);\n"
         b"EXPORT_SYMBOL_GPL(non_ext_task);\n"
         b"/* Factory sched_ext module publishes readiness after its init. */\n"
         b"atomic_t ext_module_loaded = ATOMIC_INIT(0);\n"
         b"EXPORT_SYMBOL_GPL(ext_module_loaded);\n"
         b"/* Serialized by scx_ops_enable_mutex. */\n"
         b"static bool vendor_load_tracking;\n"),
        (b"\tstatic_branch_enable_cpuslocked(&__scx_ops_enabled);",
         b"\tstatic_branch_enable_cpuslocked(&scx_internal_ops_key);\n"
         b"\tatomic_set(&non_ext_task, 0);\n"
         b"\tatomic_set(&__scx_ops_enabled, 1);\n"
         b"\tif (atomic_read(&ext_module_loaded)) {\n"
         b"\t\ttrace_android_vh_hmbird_update_load_enable(true);\n"
         b"\t\tvendor_load_tracking = true;\n\t}"),
        (b"\tscx_cgroup_lock();\n\n\tspin_lock_irq(&scx_tasks_lock);\n"
         b"\tscx_task_iter_init(&sti);\n\twhile ((p = scx_task_iter_next_filtered_locked(&sti))) {",
         b"\tscx_cgroup_lock();\n\n\tspin_lock_irq(&scx_tasks_lock);\n"
         b"\t/* Stop advertising SCX before draining tasks, as in vendor lifecycle. */\n"
         b"\tatomic_set(&__scx_ops_enabled, 0);\n"
         b"\tscx_task_iter_init(&sti);\n\twhile ((p = scx_task_iter_next_filtered_locked(&sti))) {"),
        (b"\tstatic_branch_disable_cpuslocked(&__scx_ops_enabled);",
         b"\tstatic_branch_disable_cpuslocked(&scx_internal_ops_key);\n"
         b"\tatomic_set(&non_ext_task, 1);\n"
         b"\tif (vendor_load_tracking) {\n"
         b"\t\ttrace_android_vh_hmbird_update_load_enable(false);\n"
         b"\t\tvendor_load_tracking = false;\n\t}"),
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
        print(f"ported experimental SCX state bridge: {p.relative_to(root)}")

if __name__ == "__main__":
    apply(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("."))
