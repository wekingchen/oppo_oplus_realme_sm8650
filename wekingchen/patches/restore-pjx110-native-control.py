#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Install opt-in diagnostic SCX owner and native lifecycle adapter."""
from pathlib import Path
import sys
EDITS=[
  [
    "static int bpf_scx_reg(void *kdata)\n{\n\treturn scx_ops_enable(kdata);\n}\n\nstatic void bpf_scx_unreg(void *kdata)\n{\n\tscx_ops_disable(SCX_EXIT_UNREG);\n\tkthread_flush_work(&scx_ops_disable_work);\n}",
    "#include \"pjx110-native-control.h\""
  ],
  [
    "\thelper = kthread_create_worker(0, name);\n\tif (helper)\n\t\tsched_set_fifo(helper->task);\n\treturn helper;",
    "\thelper = kthread_create_worker(0, name);\n\tif (IS_ERR(helper))\n\t\treturn NULL;\n\tsched_set_fifo(helper->task);\n\treturn helper;"
  ],
  [
    "\t\tif (atomic_read(&scx_exit_type) != SCX_EXIT_NONE)\n\t\t\tgoto err_disable;",
    "\t\tif (atomic_read(&scx_exit_type) != SCX_EXIT_NONE) {\n\t\t\tret = -ECANCELED;\n\t\t\tgoto err_disable;\n\t\t}"
  ],
  ["static atomic_t scx_exit_type = ATOMIC_INIT(SCX_EXIT_DONE);","static atomic_t scx_exit_type = ATOMIC_INIT(SCX_EXIT_DONE);\n/* Serialize report publication with worker claim and generation reset.\n * Worker never holds this lock while draining tasks or taking mutexes. */\nstatic DEFINE_RAW_SPINLOCK(pjx110_exit_lock);"],
  ["\tconst char *reason;\n\tint i, cpu, type;\n\n\ttype = atomic_read(&scx_exit_type);","\tconst char *reason;\n\tint i, cpu, type;\n\tunsigned long exit_flags;\n\n\traw_spin_lock_irqsave(&pjx110_exit_lock, exit_flags);\n\ttype = atomic_read(&scx_exit_type);"],
  ["\t\tif (type == SCX_EXIT_NONE || type == SCX_EXIT_DONE)\n\t\t\treturn;\n\t\tif (atomic_try_cmpxchg(&scx_exit_type, &type, SCX_EXIT_DONE))\n\t\t\tbreak;\n\t}\n\n\tcancel_delayed_work_sync(&scx_watchdog_work);","\t\tif (type == SCX_EXIT_NONE || type == SCX_EXIT_DONE) {\n\t\t\traw_spin_unlock_irqrestore(&pjx110_exit_lock, exit_flags);\n\t\t\treturn;\n\t\t}\n\t\tif (atomic_try_cmpxchg(&scx_exit_type, &type, SCX_EXIT_DONE))\n\t\t\tbreak;\n\t}\n\traw_spin_unlock_irqrestore(&pjx110_exit_lock, exit_flags);\n\n\tcancel_delayed_work_sync(&scx_watchdog_work);"],
  ["\tint none = SCX_EXIT_NONE;\n\tva_list args;\n\n\tif (!atomic_try_cmpxchg(&scx_exit_type, &none, type))\n\t\treturn;\n\tpjx110_md_record_error(26);","\tint none = SCX_EXIT_NONE;\n\tva_list args;\n\tunsigned long exit_flags;\n\n\t/* Explicit disable may queue the worker before irq_work fires.\n\t * Do not let it claim this exit before the report is complete. */\n\traw_spin_lock_irqsave(&pjx110_exit_lock, exit_flags);\n\tif (!atomic_try_cmpxchg(&scx_exit_type, &none, type)) {\n\t\traw_spin_unlock_irqrestore(&pjx110_exit_lock, exit_flags);\n\t\treturn;\n\t}\n\tpjx110_md_record_error(26);"],
  ["\tva_end(args);\n\n\tirq_work_queue(&scx_ops_error_irq_work);","\tva_end(args);\n\traw_spin_unlock_irqrestore(&pjx110_exit_lock, exit_flags);\n\n\tirq_work_queue(&scx_ops_error_irq_work);"],
  ["\tunsigned long  long total_start = sched_clock();\n\n\tmutex_lock(&scx_ops_enable_mutex);","\tunsigned long  long total_start = sched_clock();\n\tunsigned long exit_flags;\n\n\tmutex_lock(&scx_ops_enable_mutex);"],
  ["\tmemset(&scx_exit_info, 0, sizeof(scx_exit_info));\n\tatomic_set(&scx_exit_type, SCX_EXIT_NONE);","\traw_spin_lock_irqsave(&pjx110_exit_lock, exit_flags);\n\tmemset(&scx_exit_info, 0, sizeof(scx_exit_info));\n\tatomic_set(&scx_exit_type, SCX_EXIT_NONE);\n\traw_spin_unlock_irqrestore(&pjx110_exit_lock, exit_flags);"]
]

def apply(root):
    p=root/"kernel/sched/ext.c"
    data=p.read_bytes()
    for old,new in EDITS:
        a,b=old.encode(),new.encode()
        if data.count(a)!=1:
            raise ValueError("native control anchor missing or ambiguous: "+old[:80])
        data=data.replace(a,b,1)
    h=root/"kernel/sched/pjx110-native-control.h"
    if h.exists():
        raise ValueError("refuse overwrite of native control header")
    content=(Path(__file__).resolve().parents[1]/"runtime"/h.name).read_bytes()
    p.write_bytes(data)
    h.write_bytes(content)

if __name__=="__main__":
    apply(Path(sys.argv[1]) if len(sys.argv)>1 else Path("."))
