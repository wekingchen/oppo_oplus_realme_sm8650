#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Connect normalized WALT sampling to the real SCX tick and teardown."""
from pathlib import Path
import sys
EDITS=[
  [
    "static void task_tick_scx(struct rq *rq, struct task_struct *curr, int queued)\n{\n\tupdate_curr_scx(rq);",
    "static void task_tick_scx(struct rq *rq, struct task_struct *curr, int queued)\n{\n\tupdate_curr_scx(rq);\n\tpjx110_sample_load();"
  ],
  [
    "\t/* Stock reasons 0=normal, 1=watchdog; unimplemented causes are unavailable. */\n\tpjx110_md_record_switch",
    "\t/* All SCX task callbacks have drained. */\n\tpjx110_reset_load();\n\t/* Stock reasons 0=normal, 1=watchdog; unimplemented causes are unavailable. */\n\tpjx110_md_record_switch"
  ]
]
def apply(root):
    p=root/"kernel/sched/ext.c"
    data=p.read_bytes()
    for old,new in EDITS:
        a,b=old.encode(),new.encode()
        if data.count(a)!=1 or b in data:
            raise ValueError("WALT sampling anchor missing or ambiguous")
        data=data.replace(a,b,1)
    p.write_bytes(data)
if __name__=="__main__":
    apply(Path(sys.argv[1]) if len(sys.argv)>1 else Path("."))
