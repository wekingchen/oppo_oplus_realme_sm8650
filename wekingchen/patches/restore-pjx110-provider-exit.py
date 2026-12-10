#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Use SCX's existing asynchronous exit on native provider loss."""
from pathlib import Path
import sys
EDITS=[
  [
    "\tscx_watchdog_timestamp = jiffies;\n\n\tfor_each_online_cpu(cpu) {",
    "\tscx_watchdog_timestamp = jiffies;\n\n\t/* Catch provider loss even if no native task receives a tick. */\n\tif (pjx110_provider_failed())\n\t\treturn;\n\n\tfor_each_online_cpu(cpu) {"
  ],
  [
    "\tupdate_curr_scx(rq);\n\tpjx110_sample_load();",
    "\tupdate_curr_scx(rq);\n\tif (pjx110_provider_failed()) {\n\t\tcurr->scx->slice = 0;\n\t\tresched_curr(rq);\n\t\treturn;\n\t}\n\tpjx110_sample_load();"
  ]
]
def apply(root):
    p=root/"kernel/sched/ext.c"
    data=p.read_bytes()
    for old,new in EDITS:
        a,b=old.encode(),new.encode()
        if data.count(a)!=1 or b in data:
            raise ValueError("provider loss anchor missing, ambiguous or applied")
        data=data.replace(a,b,1)
    p.write_bytes(data)
if __name__=="__main__":
    apply(Path(sys.argv[1]) if len(sys.argv)>1 else Path("."))
