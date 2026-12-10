#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Initialize every SCX rq field, including counters/flags left untouched by init_dsq.
Do not confuse an initialized runqueue with a functional HMBIRD lifecycle.
"""
from pathlib import Path
import sys

OLD = b'\t\trq->scx = kmalloc(sizeof(struct scx_rq), GFP_KERNEL);\n\t\tif (rq->scx)\n\t\t\trq->scx->rq = rq;\n\t\telse\n\t\t\tpr_err("fatal error : alloc rq->scx failed!!!\\n");'
NEW = b'\t\t/* All SCX counters, flags and non-list state start at zero. */\n\t\trq->scx = kzalloc(sizeof(struct scx_rq), GFP_KERNEL);\n\t\tBUG_ON(!rq->scx);\n\t\trq->scx->rq = rq;'

def apply(root):
    p=root/"kernel/sched/ext.c"
    data=p.read_bytes()
    if data.count(OLD)!=1:
        raise ValueError("SCX rq allocation anchor missing or ambiguous")
    p.write_bytes(data.replace(OLD,NEW,1))

if __name__=="__main__":
    apply(Path(sys.argv[1]) if len(sys.argv)>1 else Path("."))
