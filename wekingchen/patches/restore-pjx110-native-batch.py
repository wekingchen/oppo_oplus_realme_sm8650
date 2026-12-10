#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Install the experimental, stock-evidenced PJX110 native DSQ bridge.
This intentionally preserves the normal SLIM/BPF path and is not flashable.
"""
from pathlib import Path
import sys
EDITS={
  "include/trace/hooks/sched.h": [
    [
      "#endif /* _TRACE_HOOK_SCHED_H */",
      "DECLARE_HOOK(android_vh_get_util,\n\tTP_PROTO(int cpu, struct task_struct *p, u64 *util),\n\tTP_ARGS(cpu, p, util));\n\nDECLARE_HOOK(android_vh_scx_cpu_exclusive,\n\tTP_PROTO(int cpu, int *exclusive),\n\tTP_ARGS(cpu, exclusive));\n\nDECLARE_HOOK(android_vh_scx_consume_dsq_allowed,\n\tTP_PROTO(struct rq *rq, struct rq_flags *rf, int dsq_type, int *allowed),\n\tTP_ARGS(rq, rf, dsq_type, allowed));\n\n#endif /* _TRACE_HOOK_SCHED_H */"
    ]
  ],
  "kernel/sched/vendor_hooks.c": [
    [
      "EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_check_preempt_curr_scx);\n",
      "EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_check_preempt_curr_scx);\nEXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_get_util);\nEXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_scx_cpu_exclusive);\nEXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_scx_consume_dsq_allowed);\n"
    ]
  ],
  "kernel/sched/ext.h": [
    [
      "extern atomic_t non_ext_task;\nextern atomic_t ext_module_loaded;",
      "extern atomic_t non_ext_task;\nextern atomic_t ext_module_loaded;\n/* Stock PJX110 five inline masks (no offstack cpumask). */\nstruct scx_iso_masks {\n\tcpumask_var_t ex_free;\n\tcpumask_var_t exclusive;\n\tcpumask_var_t partial;\n\tcpumask_var_t big;\n\tcpumask_var_t little;\n};\nextern struct scx_iso_masks iso_masks;\nvoid scx_get_md_info(unsigned long *vaddr, unsigned long *size);\n#ifdef CONFIG_CGROUP_SCHED\nvoid pjx110_tg_online(struct task_group *tg);\n#endif"
    ]
  ],
  "kernel/sched/sched.h": [
    [
      "\tANDROID_VENDOR_DATA_ARRAY(1, 4);\n#endif\n\n\tANDROID_KABI_RESERVE(1);\n\tANDROID_KABI_RESERVE(2);",
      "\tANDROID_VENDOR_DATA_ARRAY(1, 4);\n#endif\n\n#ifdef CONFIG_SLIM_SCHED\n\tANDROID_KABI_USE(1, int scx_deadline_idx);\n#else\n\tANDROID_KABI_RESERVE(1);\n#endif\n\tANDROID_KABI_RESERVE(2);"
    ]
  ],
  "kernel/sched/core.c": [
    [
      "\tif (parent)\n\t\tsched_online_group(tg, parent);\n\n#ifdef CONFIG_UCLAMP_TASK_GROUP",
      "\tif (parent)\n\t\tsched_online_group(tg, parent);\n#ifdef CONFIG_SLIM_SCHED\n\tpjx110_tg_online(tg);\n#endif\n\n#ifdef CONFIG_UCLAMP_TASK_GROUP"
    ]
  ],
  "kernel/sched/ext.c": [
    [
      "static bool ops_cpu_valid(s32 cpu)\n{\n\treturn likely(cpu >= 0 && cpu < nr_cpu_ids && cpu_possible(cpu));\n}",
      "static bool ops_cpu_valid(s32 cpu)\n{\n\treturn likely(cpu >= 0 && cpu < nr_cpu_ids && cpu_possible(cpu));\n}\n\n#include \"pjx110-native-runtime.h\""
    ],
    [
      "\tdispatch_enqueue(&scx_dsq_global, p, enq_flags);\n}\n\nstatic bool watchdog_task_watched",
      "\tdispatch_enqueue(pjx110_task_dsq(p), p, enq_flags);\n}\n\nstatic bool watchdog_task_watched"
    ],
    [
      "\t\tp = entity->task;\n\t\ttask_rq = task_rq(p);\n\t\tif (rq == task_rq)",
      "\t\tp = entity->task;\n\t\tif (pjx110_misfit(rq, p, dsq))\n\t\t\tcontinue;\n\t\ttask_rq = task_rq(p);\n\t\tif (rq == task_rq)"
    ],
    [
      "\tif (consume_dispatch_q(rq, rf, &scx_dsq_global))\n\t\treturn 1;\n\n\tif (!SCX_HAS_OP(dispatch))",
      "\tif (consume_dispatch_q(rq, rf, &scx_dsq_global) || pjx110_consume(rq, rf))\n\t\treturn 1;\n\n\tif (!SCX_HAS_OP(dispatch))"
    ],
    [
      "\t\tif (consume_dispatch_q(rq, rf, &scx_dsq_global))\n\t\t\treturn 1;",
      "\t\tif (consume_dispatch_q(rq, rf, &scx_dsq_global) || pjx110_consume(rq, rf))\n\t\t\treturn 1;"
    ],
    [
      "\tinit_dsq(&scx_dsq_global, SCX_DSQ_GLOBAL);\n#ifdef CONFIG_SMP",
      "\tinit_dsq(&scx_dsq_global, SCX_DSQ_GLOBAL);\n\tpjx110_init_queues();\n#ifdef CONFIG_SMP"
    ],
    [
      "\tINIT_DELAYED_WORK(&scx_watchdog_work, scx_watchdog_workfn);\n\tscx_cgroup_config_knobs();",
      "\tINIT_DELAYED_WORK(&scx_watchdog_work, scx_watchdog_workfn);\n\tpjx110_init_md();\n\tscx_cgroup_config_knobs();"
    ],
    [
      "\tif (!atomic_try_cmpxchg(&scx_exit_type, &none, type))\n\t\treturn;\n\n\tei->bt_len",
      "\tif (!atomic_try_cmpxchg(&scx_exit_type, &none, type))\n\t\treturn;\n\tpjx110_md_record_error(26); /* SCX_OPS_ERR in the stock BTF enum */\n\n\tei->bt_len"
    ],
    [
      "\tif (scx_switch_all_req)\n\t\tstatic_branch_enable_cpuslocked(&__scx_switched_all);\n\n\tcpus_read_unlock();",
      "\tif (scx_switch_all_req)\n\t\tstatic_branch_enable_cpuslocked(&__scx_switched_all);\n\tpjx110_md_record_switch(true,true,0);\n\n\tcpus_read_unlock();"
    ],
    [
      "\tWARN_ON_ONCE(scx_ops_set_enable_state(SCX_OPS_DISABLED) !=\n\t\t     SCX_OPS_DISABLING);\n\n\tscx_cgroup_config_knobs();",
      "\tWARN_ON_ONCE(scx_ops_set_enable_state(SCX_OPS_DISABLED) !=\n\t\t     SCX_OPS_DISABLING);\n\t/* Stock reasons 0=normal, 1=watchdog; unimplemented causes are unavailable. */\n\tpjx110_md_record_switch(true,false,type==SCX_EXIT_ERROR_STALL ? 1 :\n\t\t(type==SCX_EXIT_UNREG ? 0 : ~0UL));\n\n\tscx_cgroup_config_knobs();"
    ]
  ]
}
MULTIPLE={("kernel/sched/ext.c",2):2}

def apply(root):
    changes={}
    for name, edits in EDITS.items():
        p=root/name
        data=p.read_bytes()
        for i,(old,new) in enumerate(edits):
            a,b=old.encode(),new.encode()
            expected=MULTIPLE.get((name,i),1)
            if data.count(a)!=expected:
                raise ValueError(f"{name}: anchor {i}: expected {expected} exact matches")
            data=data.replace(a,b,expected)
        changes[p]=data
    base=Path(__file__).resolve().parents[1]
    for name in ("pjx110-native-policy.h","pjx110-native-runtime.h","pjx110-minidump-layout.h","pjx110-minidump-record.h"):
        p=root/"kernel/sched"/name
        if p.exists():
            raise ValueError(f"would overwrite existing {p}")
        source=base/("runtime" if name.startswith("pjx110-native-") else "staging")/name
        changes[p]=source.read_bytes()
    for p,data in changes.items():
        p.write_bytes(data)
        print(f"installed batch: {p.relative_to(root)}")

if __name__=="__main__":
    apply(Path(sys.argv[1]) if len(sys.argv)>1 else Path("."))
