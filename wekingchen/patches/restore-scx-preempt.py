#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Experimental vendor preemption callback bridge.
Stock PJX110 BTF and game_opt ELF establish the callback ABI and positive result.
Donor: ferstar/realme_GT5pro-AndroidV-common-source
392b985b77b1ce7f9082520be71073d5f09243db (ext.c, trace/hooks/sched.h).
Use the existing SLIM slice-expiry preemption mechanism; not a full HMBIRD policy.
"""
from pathlib import Path
import sys

EDITS = {
    "include/trace/hooks/sched.h": [
        (b"#endif /* _TRACE_HOOK_SCHED_H */",
         b"DECLARE_HOOK(android_vh_check_preempt_curr_scx,\n"
         b"\tTP_PROTO(struct rq *rq, struct task_struct *p, int wake_flags, int *check_result),\n"
         b"\tTP_ARGS(rq, p, wake_flags, check_result));\n\n"
         b"#endif /* _TRACE_HOOK_SCHED_H */"),
    ],
    "kernel/sched/vendor_hooks.c": [
        (b"EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_hmbird_update_load);\n",
         b"EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_hmbird_update_load);\n"
         b"EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_check_preempt_curr_scx);\n"),
    ],
    "kernel/sched/ext.c": [
        (b"static void check_preempt_curr_scx(struct rq *rq, struct task_struct *p,int wake_flags) {}",
         b"static void check_preempt_curr_scx(struct rq *rq, struct task_struct *p, int wake_flags)\n"
         b"{\n\tstruct task_struct *curr = rq->curr;\n\tint check_result = -1;\n\n"
         b"\tlockdep_assert_rq_held(rq);\n"
         b"\t/* Vendor game_opt directly dereferences both SCX entities. */\n"
         b"\tif (!scx_enabled() || scx_ops_enable_state() != SCX_OPS_ENABLED ||\n"
         b"\t    !atomic_read(&ext_module_loaded) || !curr || curr == p ||\n"
         b"\t    curr->sched_class != &ext_sched_class || p->sched_class != &ext_sched_class ||\n"
         b"\t    !curr->scx || !p->scx || task_rq(p) != rq ||\n"
         b"\t    !cpumask_test_cpu(cpu_of(rq), p->cpus_ptr))\n"
         b"\t\treturn;\n\n"
         b"\ttrace_android_vh_check_preempt_curr_scx(rq, p, wake_flags, &check_result);\n"
         b"\tif (check_result > 0) {\n"
         b"\t\t/* SLIM balance_one otherwise retains a victim with time left. */\n"
         b"\t\tcurr->scx->slice = 0;\n"
         b"\t\tresched_curr(rq);\n\t}\n}"),
        (b" * - check_preempt_curr: NOOP as it isn't useful in the wakeup path because the\n"
         b" *   task isn't tied to the CPU at that point. Preemption is implemented by\n"
         b" *   resetting the victim task's slice to 0 and triggering reschedule on the\n"
         b" *   target CPU.",
         b" * - check_preempt_curr: guarded vendor callback for same-rq SCX tasks.\n"
         b" *   Positive requests expire the victim slice and trigger rescheduling;\n"
         b" *   other requests preserve existing BPF scheduler policy."),
    ],
}

def apply(root):
    changes = {}
    for name, edits in EDITS.items():
        p = root / name
        data = p.read_bytes()
        for old, new in edits:
            if data.count(old) != 1:
                raise ValueError(f"{name}: missing/ambiguous anchor: {old!r}")
            data = data.replace(old, new, 1)
        changes[p] = data
    for p, data in changes.items():
        p.write_bytes(data)
        print(f"ported experimental SCX preemption: {p.relative_to(root)}")

if __name__ == "__main__":
    apply(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("."))
