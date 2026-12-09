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
  ]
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
