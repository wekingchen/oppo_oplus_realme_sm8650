#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Correct ownership of dynamic SCX entities in the pinned common fork paths."""
from pathlib import Path
import sys

EDITS = {
  "kernel/sched/ext.c": [
    [
      "void scx_pre_fork(struct task_struct *p)\n{\n\tp->scx = kzalloc(sizeof(struct sched_ext_entity), GFP_KERNEL);\n\tif (!p->scx) {\n\t\tgoto lock;\n\t}\n\n\tp->scx->dsq = NULL;",
      "int scx_pre_fork(struct task_struct *p)\n{\n\tp->scx = kzalloc(sizeof(struct sched_ext_entity), GFP_KERNEL);\n\tif (!p->scx)\n\t\treturn -ENOMEM;\n\n\tINIT_LIST_HEAD(&p->scx->tasks_node);\n\tp->scx->dsq = NULL;"
    ],
    [
      "lock:\n\tpercpu_down_read(&scx_fork_rwsem);\n}\n\nint scx_fork",
      "\tpercpu_down_read(&scx_fork_rwsem);\n\treturn 0;\n}\n\nint scx_fork"
    ],
    [
      "void scx_cancel_fork(struct task_struct *p)\n{\n\tif (scx_enabled())\n\t\tscx_ops_disable_task(p);\n\tpercpu_up_read(&scx_fork_rwsem);\n}",
      "void scx_cancel_fork(struct task_struct *p)\n{\n\t/* Only successful pre_fork holds the fork read semaphore. */\n\tif (scx_enabled() && (p->scx->flags &\n\t\t\t    (SCX_TASK_OPS_PREPPED | SCX_TASK_OPS_ENABLED))) {\n\t\tstruct rq_flags rf;\n\t\tstruct rq *rq = task_rq_lock(p, &rf);\n\n\t\tscx_ops_disable_task(p);\n\t\ttask_rq_unlock(rq, p, &rf);\n\t}\n\tpercpu_up_read(&scx_fork_rwsem);\n}"
    ],
    [
      "void sched_ext_free(struct task_struct *p)\n{\n\tunsigned long flags;\n\n\tspin_lock_irqsave",
      "void sched_ext_free(struct task_struct *p)\n{\n\tunsigned long flags;\n\n\tif (!p->scx)\n\t\treturn;\n\tspin_lock_irqsave"
    ]
  ],
  "kernel/sched/ext.h": [
    [
      "void scx_pre_fork(struct task_struct *p);",
      "int scx_pre_fork(struct task_struct *p);"
    ],
    [
      "static inline void scx_pre_fork(struct task_struct *p) {}",
      "static inline int scx_pre_fork(struct task_struct *p) { return 0; }"
    ]
  ],
  "kernel/sched/core.c": [
    [
      "\tscx_pre_fork(p);\n\n\tif (dl_prio(p->prio)) {",
      "\tret = scx_pre_fork(p);\n\tif (ret)\n\t\treturn ret;\n\n\tif (dl_prio(p->prio)) {"
    ]
  ],
  "kernel/fork.c": [
    [
      "\terr = arch_dup_task_struct(tsk, orig);\n\tif (err)\n\t\tgoto free_tsk;\n\n\terr = alloc_thread_stack_node(tsk, node);",
      "\terr = arch_dup_task_struct(tsk, orig);\n\tif (err)\n\t\tgoto free_tsk;\n\n#ifdef CONFIG_SLIM_SCHED\n\t/* A duplicated task never owns its parent's dynamically allocated SCX. */\n\ttsk->scx = NULL;\n#endif\n\terr = alloc_thread_stack_node(tsk, node);"
    ],
    [
      "\ttrace_android_vh_free_task(tsk);\n#ifndef CONFIG_THREAD_INFO_IN_TASK",
      "\ttrace_android_vh_free_task(tsk);\n#ifdef CONFIG_SLIM_SCHED\n\t/* Normal exit has detached SCX in sched_ext_free(); aborted forks\n\t * have canceled ops before reaching free_task. Keep the entity alive\n\t * for the existing vendor free-task tracepoint, then release it. */\n\tkfree(tsk->scx);\n\ttsk->scx = NULL;\n#endif\n#ifndef CONFIG_THREAD_INFO_IN_TASK"
    ]
  ]
}

def apply(root):
    changes={}
    for name, edits in EDITS.items():
        p=root/name
        data=p.read_bytes()
        for old,new in edits:
            a,b=old.encode(),new.encode()
            if data.count(a)!=1 or b in data:
                raise ValueError(f"{name}: missing, ambiguous or applied SCX lifetime anchor")
            data=data.replace(a,b,1)
        changes[p]=data
    for p,data in changes.items():
        p.write_bytes(data)
        print(f"fixed SCX task lifetime: {p.relative_to(root)}")

if __name__=="__main__":
    apply(Path(sys.argv[1]) if len(sys.argv)>1 else Path("."))
