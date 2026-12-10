#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Install native DSQ quota accounting at actual execution/enqueue events."""
from pathlib import Path
import sys
EDITS=[
  [
    "\tdelta_exec = now - curr->se.exec_start;\n\tcurr->se.exec_start = now;\n\tcurr->se.sum_exec_runtime += delta_exec;",
    "\tdelta_exec = now - curr->se.exec_start;\n\tcurr->se.exec_start = now;\n\tpjx110_account_runtime(rq, curr, delta_exec);\n\tcurr->se.sum_exec_runtime += delta_exec;"
  ],
  [
    "\tif (sticky_cpu == cpu_of(rq))\n\t\tgoto local_norefill;\n\n\t/*",
    "\tif (sticky_cpu == cpu_of(rq))\n\t\tgoto local_norefill;\n\n\t/* A fresh enqueue has no inherited native dispatch origin. */\n\tp->scx->gdsq_idx = -1;\n\n\t/*"
  ],
  [
    "\tp->scx->top_task_prop = 0;\n",
    "\tp->scx->top_task_prop = 0;\n\tp->scx->gdsq_idx = -1;\n"
  ],
  [
    "\t/* All SCX task callbacks have drained. */\n\tpjx110_reset_load();",
    "\t/* All SCX task callbacks have drained. */\n\tpjx110_reset_load();\n\tpjx110_reset_rounds();"
  ]
]
def apply(root):
    p=root/"kernel/sched/ext.c"
    data=p.read_bytes()
    for old,new in EDITS:
        a,b=old.encode(),new.encode()
        if data.count(a)!=1 or b in data:
            raise ValueError("quota anchor missing, ambiguous or applied")
        data=data.replace(a,b,1)
    p.write_bytes(data)
if __name__=="__main__":
    apply(Path(sys.argv[1]) if len(sys.argv)>1 else Path("."))
