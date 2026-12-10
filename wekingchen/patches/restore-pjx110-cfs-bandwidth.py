#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""CPU bandwidth experiment: preserve the public Run28 scheduler structures.
Keep the empty cfs_bandwidth member and all original cfs_rq/task_group fields.
New state lives in allocation wrappers and separate root storage, without
__GENKSYMS__ tricks, CRC overrides, or reuse of vendor-reserved fields.
Only apply to the pinned PJX110 arm64 CPU profile.
"""
import argparse
import re
from pathlib import Path

def once(s, old, new):
    if s.count(old) != 1:
        raise ValueError("expected one anchor: " + old[:180])
    return s.replace(old, new, 1)

FIELDS = ("runtime_enabled", "runtime_remaining", "throttled_pelt_idle",
          "throttled_clock", "throttled_clock_pelt", "throttled_clock_pelt_time",
          "throttled", "throttle_count", "throttled_list")

def transform(files):
    h = files["sched.h"]
    # The original cfs_bandwidth is an empty (zero-sized) type when disabled.
    # Leave it in task_group, including its name, offset and type.
    old = re.search(r"struct cfs_bandwidth \{\n#ifdef CONFIG_CFS_BANDWIDTH\n(.*?)#endif\n\};",h,re.S)
    if not old:
        raise ValueError("missing original CFS group bandwidth type")
    h = once(h,old.group(0),"struct cfs_bandwidth { };\n\n"
             "struct pjx110_cfs_bandwidth {\n"+old.group(1)+"};")
    # The normal group allocation is extended, not the externally visible type.
    anchor = "\n#ifdef CONFIG_FAIR_GROUP_SCHED\n#define ROOT_TASK_GROUP_LOAD"
    h = once(h,anchor, """
struct pjx110_task_group_storage {
	struct task_group base;
	struct pjx110_cfs_bandwidth bandwidth;
};

extern struct pjx110_cfs_bandwidth pjx110_root_tg_bw;

static inline struct pjx110_cfs_bandwidth *pjx110_tg_bw(struct task_group *tg)
{
	if (tg == &root_task_group)
		return &pjx110_root_tg_bw;
	return &container_of(tg, struct pjx110_task_group_storage, base)->bandwidth;
}

"""+anchor)
    old = re.search(r"#ifdef CONFIG_CFS_BANDWIDTH\n(\tint\s+runtime_enabled;.*?\n)#endif /\* CONFIG_CFS_BANDWIDTH \*/",h,re.S)
    if not old:
        raise ValueError("missing original CFS runqueue bandwidth fields")
    fields=old.group(1)
    h=once(h,old.group(0),"")
    anchor="\n#ifdef CONFIG_SCHED_CLASS_EXT\n/* scx_rq->flags"
    h=once(h,anchor,"\nstruct pjx110_cfs_rq_bw {\n"
        "\tstruct cfs_rq *owner;\n"+fields+"};\n\n"
        "struct pjx110_cfs_rq_storage {\n\tstruct cfs_rq base;\n"
        "\tstruct pjx110_cfs_rq_bw bandwidth;\n};\n\n"
        "DECLARE_PER_CPU(struct pjx110_cfs_rq_bw, pjx110_root_rq_bw);\n"+anchor)
    anchor="\n#define MDF_PUSH\t0x01"
    h=once(h,anchor,"""
static inline struct pjx110_cfs_rq_bw *pjx110_rq_bw(struct cfs_rq *cfs_rq)
{
	if (cfs_rq->tg == &root_task_group)
		return &per_cpu(pjx110_root_rq_bw, cpu_of(cfs_rq->rq));
	return &container_of(cfs_rq, struct pjx110_cfs_rq_storage, base)->bandwidth;
}
"""+anchor)
    # Only private function declarations change; the embedded type stays empty.
    for name in ("init_cfs_bandwidth", "__refill_cfs_bandwidth_runtime", "start_cfs_bandwidth"):
        h=once(h,name+"(struct cfs_bandwidth *cfs_b)",name+"(struct pjx110_cfs_bandwidth *cfs_b)")
    result={"sched.h":h}
    for name in ("core.c","fair.c","debug.c","pelt.h"):
        s=files[name]
        s=s.replace("struct cfs_bandwidth *","struct pjx110_cfs_bandwidth *")
        s=s.replace("struct cfs_bandwidth,","struct pjx110_cfs_bandwidth,")
        s=s.replace("&root_task_group.cfs_bandwidth","pjx110_tg_bw(&root_task_group)")
        s=s.replace("&tg->parent->cfs_bandwidth","pjx110_tg_bw(tg->parent)")
        s=s.replace("&tg->cfs_bandwidth","pjx110_tg_bw(tg)")
        s=s.replace("tg->cfs_bandwidth.","pjx110_tg_bw(tg)->")
        s=re.sub(r"\b(cfs_rq|pcfs_rq)->("+"|".join(FIELDS)+r")\b",
                 r"pjx110_rq_bw(\1)->\2",s)
        if name=="core.c":
            s=once(s,"task_group_cache = KMEM_CACHE(task_group, 0);",
                   "task_group_cache = kmem_cache_create(\"task_group\",\n"
                   "\t\tsizeof(struct pjx110_task_group_storage),\n"
                   "\t\t__alignof__(struct pjx110_task_group_storage), 0, NULL);\n"
                   "\tBUG_ON(!task_group_cache);")
        if name=="fair.c":
            s=once(s,"void init_cfs_bandwidth(struct pjx110_cfs_bandwidth *cfs_b)\n{",
                """/* The root objects never come from the extended allocation caches. */
struct pjx110_cfs_bandwidth pjx110_root_tg_bw;
DEFINE_PER_CPU(struct pjx110_cfs_rq_bw, pjx110_root_rq_bw);

static_assert(offsetof(struct pjx110_task_group_storage, base) == 0);
static_assert(offsetof(struct pjx110_cfs_rq_storage, base) == 0);

void init_cfs_bandwidth(struct pjx110_cfs_bandwidth *cfs_b)
{""")
            s=once(s,"cfs_rq = kzalloc_node(sizeof(struct cfs_rq),",
                   "cfs_rq = kzalloc_node(sizeof(struct pjx110_cfs_rq_storage),")
            # RCU iteration over sidecar list nodes; owner is immutable after init.
            s=once(s,"static void distribute_cfs_runtime(struct pjx110_cfs_bandwidth *cfs_b)\n{\n\tstruct cfs_rq *cfs_rq;",
                   "static void distribute_cfs_runtime(struct pjx110_cfs_bandwidth *cfs_b)\n{\n\tstruct pjx110_cfs_rq_bw *bw;")
            s=once(s,"list_for_each_entry_rcu(cfs_rq, &cfs_b->throttled_cfs_rq,\n\t\t\t\tthrottled_list) {\n\t\tstruct rq *rq = rq_of(cfs_rq);",
                   "list_for_each_entry_rcu(bw, &cfs_b->throttled_cfs_rq,\n\t\t\t\tthrottled_list) {\n\t\tstruct cfs_rq *cfs_rq = bw->owner;\n\t\tstruct rq *rq = rq_of(cfs_rq);")
            # sched_init sets rq->cpu later than init_tg_cfs_entry; use the
            # explicit cpu argument for early root storage initialization.
            s=once(s,"static void init_cfs_rq_runtime(struct cfs_rq *cfs_rq)\n{\n"
                     "\tpjx110_rq_bw(cfs_rq)->runtime_enabled = 0;\n"
                     "\tINIT_LIST_HEAD(&pjx110_rq_bw(cfs_rq)->throttled_list);\n}",
                     """static void init_cfs_rq_runtime(struct cfs_rq *cfs_rq, int cpu)
{
	struct pjx110_cfs_rq_bw *bw;

	if (cfs_rq->tg == &root_task_group)
		bw = &per_cpu(pjx110_root_rq_bw, cpu);
	else
		bw = pjx110_rq_bw(cfs_rq);
	bw->owner = cfs_rq;
	bw->runtime_enabled = 0;
	INIT_LIST_HEAD(&bw->throttled_list);
}""")
            s=once(s,"static void init_cfs_rq_runtime(struct cfs_rq *cfs_rq) {}",
                     "static void init_cfs_rq_runtime(struct cfs_rq *cfs_rq, int cpu) {}")
            s=once(s,"init_cfs_rq_runtime(cfs_rq);","init_cfs_rq_runtime(cfs_rq, cpu);")
        if re.search(r"\b(?:p?cfs_rq)->(?:"+"|".join(FIELDS)+r")\b",s):
            raise ValueError("unconverted bandwidth member in "+name)
        if re.search(r"->cfs_bandwidth\b|\.cfs_bandwidth\b",s):
            raise ValueError("unconverted group bandwidth in "+name)
        result[name]=s
    # All five files are prepared before writing any of them.
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    a=p.parse_args()
    names=("sched.h","core.c","fair.c","debug.c","pelt.h")
    paths={n:a.root/"kernel/sched"/n for n in names}
    result=transform({n:p.read_text() for n,p in paths.items()})
    for n,s in result.items():
        paths[n].write_text(s)
    print("PJX110 CFS sidecar source anchors passed; actual ABI and runtime remain unverified")

if __name__=="__main__":
    main()
