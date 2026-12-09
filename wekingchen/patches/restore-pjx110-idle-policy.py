#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Use the stock-evidenced idle eligibility in the diagnostic select path."""
from pathlib import Path
import sys
EDITS=[
  [
    "static s32 scx_select_cpu_dfl(struct task_struct *p, s32 prev_cpu, u64 wake_flags)\n{\n\ts32 cpu = -1;",
    "static s32 scx_select_cpu_dfl(struct task_struct *p, s32 prev_cpu, u64 wake_flags)\n{\n\ts32 cpu = -1;\n\tcpumask_t native_allowed;\n\tconst struct cpumask *idle_allowed = p->cpus_ptr;\n\n\tif (pjx110_active()) {\n\t\tpjx110_idle_candidates(p, &native_allowed);\n\t\tidle_allowed = &native_allowed;\n\t}"
  ],
  [
    "\t    cpumask_test_cpu(cpu, p->cpus_ptr)) {\n\t\tp->scx->flags |= SCX_TASK_ENQ_LOCAL;",
    "\t    cpumask_test_cpu(cpu, idle_allowed)) {\n\t\tp->scx->flags |= SCX_TASK_ENQ_LOCAL;"
  ],
  [
    "\t\tif (cpumask_test_cpu(cpu, p->cpus_ptr)) {\n\t\t\tp->scx->flags |= SCX_TASK_ENQ_LOCAL;",
    "\t\tif (cpumask_test_cpu(cpu, idle_allowed)) {\n\t\t\tp->scx->flags |= SCX_TASK_ENQ_LOCAL;"
  ],
  [
    "\tif (test_and_clear_cpu_idle(prev_cpu)) {\n\t\tp->scx->flags |= SCX_TASK_ENQ_LOCAL;",
    "\tif ((!pjx110_active() || cpumask_test_cpu(prev_cpu, idle_allowed)) &&\n\t    test_and_clear_cpu_idle(prev_cpu)) {\n\t\tp->scx->flags |= SCX_TASK_ENQ_LOCAL;"
  ],
  [
    "\tcpu = scx_pick_idle_cpu(p->cpus_ptr);\n\tif (cpu >= 0) {",
    "\tcpu = scx_pick_idle_cpu(idle_allowed);\n\tif (cpu >= 0) {"
  ]
]
def apply(root):
    p=root/"kernel/sched/ext.c"
    data=p.read_bytes()
    for old,new in EDITS:
        a,b=old.encode(),new.encode()
        if data.count(a)!=1 or b in data:
            raise ValueError("isolation anchor missing, ambiguous or applied: "+old[:70])
        data=data.replace(a,b,1)
    p.write_bytes(data)
if __name__=="__main__":
    apply(Path(sys.argv[1]) if len(sys.argv)>1 else Path("."))
