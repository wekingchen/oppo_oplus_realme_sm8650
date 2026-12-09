#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Record actual queue activity for the future HMBIRD policy/minidump bridge.
Stock BTF establishes the fields; donor RMX5010 uses jiffies for queue age.
This does not set a timeout threshold, change queue selection or restore
the stock period/nonperiod/PCP topology. No new exported symbols.
"""
from pathlib import Path
import sys

EDITS = [
    [
        "\tif (enq_flags & SCX_ENQ_DSQ_PRIQ) {\n\t\tp->scx->dsq_flags |= SCX_TASK_DSQ_ON_PRIQ;",
        "\t/* The DSQ lock (or local rq lock) protects this empty-to-active transition. */\n\tif (!dsq->nr) {\n\t\tdsq->last_consume_at = jiffies;\n\t\tdsq->is_timeout = false;\n\t}\n\n\tif (enq_flags & SCX_ENQ_DSQ_PRIQ) {\n\t\tp->scx->dsq_flags |= SCX_TASK_DSQ_ON_PRIQ;"
    ],
    [
        "\tbool moved = false;\nretry:\n\tif (list_empty(&dsq->fifo) && !rb_first_cached(&dsq->priq))",
        "\tbool moved = false;\n#ifdef CONFIG_SMP\n\tunsigned long consume_started;\n#endif\nretry:\n\tif (list_empty(&dsq->fifo) && !rb_first_cached(&dsq->priq))"
    ],
    [
        "\tdsq->nr--;\n\tscx_rq->local_dsq.nr++;\n\tp->scx->dsq = &scx_rq->local_dsq;",
        "\tdsq->nr--;\n\t/* Successful same-rq consumption, while the source DSQ is locked. */\n\tdsq->last_consume_at = jiffies;\n\tif (!dsq->nr)\n\t\tdsq->is_timeout = false;\n\tif (!scx_rq->local_dsq.nr)\n\t\tscx_rq->local_dsq.last_consume_at = jiffies;\n\tscx_rq->local_dsq.nr++;\n\tp->scx->dsq = &scx_rq->local_dsq;"
    ],
    [
        "\tdsq->nr--;\n\tp->scx->holding_cpu = raw_smp_processor_id();\n\traw_spin_unlock(&dsq->lock);",
        "\tdsq->nr--;\n\t/* Save the reservation time; it is not yet a successful consume. */\n\tconsume_started = jiffies;\n\tif (!dsq->nr)\n\t\tdsq->is_timeout = false;\n\tp->scx->holding_cpu = raw_smp_processor_id();\n\traw_spin_unlock(&dsq->lock);"
    ],
    [
        "\tdouble_unlock_balance(rq, task_rq);\n#endif /* CONFIG_SMP */\n\tif (likely(moved))\n\t\treturn true;\n\tgoto retry;",
        "\tdouble_unlock_balance(rq, task_rq);\n\tif (likely(moved)) {\n\t\t/* A concurrent enqueue or consume may have recorded a newer event.\n\t\t * Preserve that timestamp and never account a failed migration.\n\t\t * The caller already guarantees DSQ lifetime across the retry path.\n\t\t */\n\t\traw_spin_lock(&dsq->lock);\n\t\tif (time_after(consume_started, (unsigned long)dsq->last_consume_at))\n\t\t\tdsq->last_consume_at = consume_started;\n\t\traw_spin_unlock(&dsq->lock);\n\t\treturn true;\n\t}\n#endif /* CONFIG_SMP */\n\tgoto retry;"
    ],
    [
        "\t\ttask_unlink_from_dsq(p, dsq);\n\t\tdsq->nr--;\n\t} else {\n\t\t/*\n\t\t * We're racing against dispatch_to_local_dsq()",
        "\t\ttask_unlink_from_dsq(p, dsq);\n\t\tdsq->nr--;\n\t\tif (!dsq->nr)\n\t\t\tdsq->is_timeout = false;\n\t} else {\n\t\t/*\n\t\t * We're racing against dispatch_to_local_dsq()"
    ]
]

def apply(root):
    p = root / "kernel/sched/ext.c"
    data = p.read_bytes()
    for old,new in EDITS:
        a,b=old.encode(),new.encode()
        if data.count(a)!=1:
            raise ValueError(f"{p}: missing/ambiguous anchor: {old!r}")
        data=data.replace(a,b,1)
    p.write_bytes(data)
    print("installed SCX queue activity accounting")

if __name__=="__main__":
    apply(Path(sys.argv[1]) if len(sys.argv)>1 else Path("."))
