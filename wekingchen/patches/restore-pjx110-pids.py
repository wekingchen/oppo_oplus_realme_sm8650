#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Experimental eighth cgroup controller without expanding vendor-visible arrays.

Keep the seven original controller IDs, enum and arrays intact.  The PID
controller's slot is real storage, not a CRC shim.  Core iterators, hashes,
migration, reference handling and list traversal include the extra slot.
Root/static objects and dynamically allocated tails have distinct storage.
This is pinned-source work; passing BTF/CRC alone does not prove runtime safety.
"""
import argparse
import json
import os
import re
from pathlib import Path

PATHS = ("include/linux/cgroup-defs.h", "include/linux/cgroup_subsys.h",
         "kernel/cgroup/cgroup-internal.h", "kernel/cgroup/cgroup.c",
         "kernel/cgroup/cgroup-v1.c", "kernel/cgroup/pids.c")

def once(s, old, new):
    if s.count(old) != 1:
        raise ValueError("expected one anchor: " + old[:200])
    return s.replace(old, new, 1)

HELPERS = """
/* PJX110 private controller slot, beyond the unchanged legacy objects. */
struct pjx110_cset_pids {
	struct cgroup_subsys_state *css;
	struct list_head node;
	struct css_set *owner;
};

struct pjx110_cgrp_pids {
	struct cgroup_subsys_state __rcu *css;
	struct list_head head;
};

extern struct pjx110_cset_pids pjx110_init_cset_pids;
extern struct pjx110_cgrp_pids pjx110_dfl_cgrp_pids;

static inline struct pjx110_cset_pids *pjx110_cset_tail(struct css_set *cset)
{
	if (cset == &init_css_set)
		return &pjx110_init_cset_pids;
	return (void *)(cset + 1);
}

/* Use the exact same overflow-safe offset for allocating and locating
 * the private slot; no object pointer is needed before allocation. */
static inline size_t pjx110_cgrp_base_size(int level)
{
	return struct_size((struct cgroup *)NULL, ancestors, (size_t)level + 1);
}

static inline struct pjx110_cgrp_pids *pjx110_cgrp_tail(struct cgroup *cgrp)
{
	if (cgrp == &cgrp_dfl_root.cgrp)
		return &pjx110_dfl_cgrp_pids;
	if (cgrp == &cgrp->root->cgrp)
		return (void *)(cgrp->root + 1);
	return (void *)cgrp + pjx110_cgrp_base_size(cgrp->level);
}

/* Return addresses to preserve lvalue, RCU and list operation semantics. */
static inline struct cgroup_subsys_state **
pjx110_cset_css_slot(struct css_set *cset, int id)
{
	if (id == pids_cgrp_id)
		return &pjx110_cset_tail(cset)->css;
	return &cset->subsys[id];
}

static inline struct cgroup_subsys_state __rcu **
pjx110_cgrp_css_slot(struct cgroup *cgrp, int id)
{
	if (id == pids_cgrp_id)
		return &pjx110_cgrp_tail(cgrp)->css;
	return &cgrp->subsys[id];
}

static inline struct list_head *pjx110_cset_node(struct css_set *cset, int id)
{
	if (id == pids_cgrp_id)
		return &pjx110_cset_tail(cset)->node;
	return &cset->e_cset_node[id];
}

static inline struct list_head *pjx110_cgrp_head(struct cgroup *cgrp, int id)
{
	if (id == pids_cgrp_id)
		return &pjx110_cgrp_tail(cgrp)->head;
	return &cgrp->e_csets[id];
}

static inline struct css_set *pjx110_node_cset(struct list_head *node, int id)
{
	if (id == pids_cgrp_id)
		return container_of(node, struct pjx110_cset_pids, node)->owner;
	return container_of(node, struct css_set, e_cset_node[id]);
}

#define PJX_CSET_CSS(cset, id) (*pjx110_cset_css_slot((cset), (id)))
#define PJX_CGRP_CSS(cgrp, id) (*pjx110_cgrp_css_slot((cgrp), (id)))
#define PJX_CSET_NODE(cset, id) (*pjx110_cset_node((cset), (id)))
#define PJX_CGRP_HEAD(cgrp, id) (*pjx110_cgrp_head((cgrp), (id)))

static inline size_t pjx110_cgrp_alloc_size(int level)
{
	/* Size depends only on the type and ancestor count, not an object
	 * which has yet to be allocated. Preserve overflow-safe sizing. */
	return size_add(pjx110_cgrp_base_size(level),
			sizeof(struct pjx110_cgrp_pids));
}

static inline size_t pjx110_root_alloc_size(void)
{
	return size_add(sizeof(struct cgroup_root), sizeof(struct pjx110_cgrp_pids));
}

static_assert(CGROUP_SUBSYS_COUNT == 7);
static_assert(PJX110_CGROUP_SUBSYS_COUNT == 8);
static_assert(sizeof(struct css_set) % __alignof__(struct pjx110_cset_pids) == 0);
static_assert(sizeof(struct cgroup_root) % __alignof__(struct pjx110_cgrp_pids) == 0);
static_assert(sizeof(struct cgroup) % __alignof__(struct pjx110_cgrp_pids) == 0);
static_assert(sizeof(void *) % __alignof__(struct pjx110_cgrp_pids) == 0);
"""

def transform(files):
    defs, subsys, internal, core, v1, pids = (files[n] for n in PATHS)
    # Only exclude the new controller from the legacy enum.  All other
    # inclusions (registration, names, static keys) still include it.
    defs = once(defs, "enum cgroup_subsys_id {\n#include <linux/cgroup_subsys.h>\n"
                "\tCGROUP_SUBSYS_COUNT,\n};\n#undef SUBSYS",
                "#define PJX110_LEGACY_SUBSYS_ENUM\n"
                "enum cgroup_subsys_id {\n#include <linux/cgroup_subsys.h>\n"
                "\tCGROUP_SUBSYS_COUNT,\n};\n#undef PJX110_LEGACY_SUBSYS_ENUM\n"
                "#undef SUBSYS\n\n"
                "enum {\n\tpids_cgrp_id = CGROUP_SUBSYS_COUNT,\n"
                "\tPJX110_CGROUP_SUBSYS_COUNT,\n};")
    subsys = once(subsys, "#if IS_ENABLED(CONFIG_CGROUP_PIDS)\nSUBSYS(pids)",
                  "#if IS_ENABLED(CONFIG_CGROUP_PIDS) && !defined(PJX110_LEGACY_SUBSYS_ENUM)\nSUBSYS(pids)")
    internal = internal.replace("CGROUP_SUBSYS_COUNT", "PJX110_CGROUP_SUBSYS_COUNT")
    internal = once(internal, "#define TRACE_CGROUP_PATH_LEN 1024", "#include <linux/overflow.h>\n" + HELPERS +
                    "\n#define TRACE_CGROUP_PATH_LEN 1024")
    core = core.replace("CGROUP_SUBSYS_COUNT", "PJX110_CGROUP_SUBSYS_COUNT")
    core = once(core, "EXPORT_SYMBOL_GPL(cgrp_dfl_root);",
                "EXPORT_SYMBOL_GPL(cgrp_dfl_root);\n"
                "struct pjx110_cgrp_pids pjx110_dfl_cgrp_pids;\n"
                "struct pjx110_cset_pids pjx110_init_cset_pids;")
    # Explicit expressions are pinned; no generic C expression rewriting.
    pairs = [
        ("(cgrp)->subsys[(ssid)]", "PJX_CGRP_CSS(cgrp, ssid)"),
        ("cgrp->subsys[ss->id]", "PJX_CGRP_CSS(cgrp, ss->id)"),
        ("cgrp->subsys[cft->ss->id]", "PJX_CGRP_CSS(cgrp, cft->ss->id)"),
        ("init_css_set.subsys[ss->id]", "PJX_CSET_CSS(&init_css_set, ss->id)"),
        ("init_css_set.subsys[ssid]", "PJX_CSET_CSS(&init_css_set, ssid)"),
        ("old_cset->subsys[i]", "PJX_CSET_CSS(old_cset, i)"),
        ("cset->mg_dst_cset->subsys[tset->ssid]", "PJX_CSET_CSS(cset->mg_dst_cset, tset->ssid)"),
        ("cset->subsys[tset->ssid]", "PJX_CSET_CSS(cset, tset->ssid)"),
        ("src_cset->subsys[ssid]", "PJX_CSET_CSS(src_cset, ssid)"),
        ("dst_cset->subsys[ssid]", "PJX_CSET_CSS(dst_cset, ssid)"),
        ("cset->subsys[ssid]", "PJX_CSET_CSS(cset, ssid)"),
        ("scgrp->subsys[ssid]", "PJX_CGRP_CSS(scgrp, ssid)"),
        ("dcgrp->subsys[ssid]", "PJX_CGRP_CSS(dcgrp, ssid)"),
        ("css->cgroup->subsys[ss->id]", "PJX_CGRP_CSS(css->cgroup, ss->id)"),
        ("cset->e_cset_node[ssid]", "PJX_CSET_NODE(cset, ssid)"),
        ("cset->e_cset_node[ss->id]", "PJX_CSET_NODE(cset, ss->id)"),
        ("css->cgroup->e_csets[ssid]", "PJX_CGRP_HEAD(css->cgroup, ssid)"),
        ("css->cgroup->e_csets[css->ss->id]", "PJX_CGRP_HEAD(css->cgroup, css->ss->id)"),
        ("scgrp->e_csets[ss->id]", "PJX_CGRP_HEAD(scgrp, ss->id)"),
        ("dcgrp->e_csets[ss->id]", "PJX_CGRP_HEAD(dcgrp, ss->id)"),
        ("cgrp->e_csets[ssid]", "PJX_CGRP_HEAD(cgrp, ssid)"),
        ("init_css_set.e_cset_node[ssid]", "PJX_CSET_NODE(&init_css_set, ssid)"),
        ("cgrp_dfl_root.cgrp.e_csets[ssid]", "PJX_CGRP_HEAD(&cgrp_dfl_root.cgrp, ssid)"),
    ]
    for old,new in pairs:
        # Avoid matching suffixes of longer variable names.
        pattern = r"(?<![A-Za-z0-9_>.])" + re.escape(old)
        core,n=re.subn(pattern,lambda _:new,core)
        if not n:
            raise ValueError("missing access anchor: "+old)
    # Existing hash algorithm, now includes the real eighth slot.
    anchor="void put_css_set_locked(struct css_set *cset)"
    core=once(core,anchor,"""static unsigned long pjx110_cset_hash(struct css_set *cset)
{
	struct cgroup_subsys_state *template[PJX110_CGROUP_SUBSYS_COUNT];
	struct cgroup_subsys *ss;
	int i;

	for_each_subsys(ss, i)
		template[i] = PJX_CSET_CSS(cset, i);
	return css_set_hash(template);
}

"""+anchor)
    core=once(core,"css_set_hash(cset->subsys)","pjx110_cset_hash(cset)")
    if core.count("css_set_hash(init_css_set.subsys)") != 2:
        raise ValueError("unexpected init css_set hash sites")
    core=core.replace("css_set_hash(init_css_set.subsys)","pjx110_cset_hash(&init_css_set)")
    core=once(core,"if (memcmp(template, cset->subsys, sizeof(cset->subsys)))",
              "if (memcmp(template, cset->subsys, sizeof(cset->subsys)) ||\n"
              "\t    template[pids_cgrp_id] != PJX_CSET_CSS(cset, pids_cgrp_id))")
    core=once(core,"cset = kzalloc(sizeof(*cset), GFP_KERNEL);",
              "cset = kzalloc(size_add(sizeof(*cset), sizeof(struct pjx110_cset_pids)), GFP_KERNEL);")
    core=once(core,"memcpy(cset->subsys, template, sizeof(cset->subsys));",
              "memcpy(cset->subsys, template, sizeof(cset->subsys));\n"
              "\tPJX_CSET_CSS(cset, pids_cgrp_id) = template[pids_cgrp_id];\n"
              "\tpjx110_cset_tail(cset)->owner = cset;")
    # list macros with a variable member offset cannot describe the tail.
    # Use explicit node iteration for both legacy and new controller slots.
    core=once(core,"struct css_set *cset, *cset_pos;\n\t\tstruct css_task_iter *it;",
              "struct css_set *cset;\n\t\tstruct list_head *node, *next;\n\t\tstruct css_task_iter *it;")
    core=once(core,"list_for_each_entry_safe(cset, cset_pos, &PJX_CGRP_HEAD(scgrp, ss->id),\n"
              "\t\t\t\t\t e_cset_node[ss->id]) {",
              "list_for_each_safe(node, next, &PJX_CGRP_HEAD(scgrp, ss->id)) {\n"
              "\t\t\tcset = pjx110_node_cset(node, ss->id);")
    core=once(core,"container_of(l, struct css_set, e_cset_node[it->ss->id])",
              "pjx110_node_cset(l, it->ss->id)")
    # Dynamic children: set identity before any housekeeping tail access.
    core=once(core,"cgrp = kzalloc(struct_size(cgrp, ancestors, (level + 1)), GFP_KERNEL);",
              "cgrp = kzalloc(pjx110_cgrp_alloc_size(level), GFP_KERNEL);")
    core=once(core,"if (!cgrp)\n\t\treturn ERR_PTR(-ENOMEM);\n\n\tret = percpu_ref_init",
              "if (!cgrp)\n\t\treturn ERR_PTR(-ENOMEM);\n"
              "\tcgrp->root = root;\n\tcgrp->level = level;\n\n\tret = percpu_ref_init")
    core=once(core,"ctx.root = &cgrp_dfl_root;\n\tinit_cgroup_root(&ctx);",
              "ctx.root = &cgrp_dfl_root;\n"
              "\tpjx110_init_cset_pids.owner = &init_css_set;\n\tinit_cgroup_root(&ctx);")
    v1=once(v1,"root = kzalloc(sizeof(*root), GFP_KERNEL);",
            "root = kzalloc(pjx110_root_alloc_size(), GFP_KERNEL);")
    # PIDs is the only controller accessing its private slot from outside core.
    pids=once(pids,"#include <linux/sched/task.h>",
              "#include <linux/sched/task.h>\n#include \"cgroup-internal.h\"")
    if pids.count("cset->subsys[pids_cgrp_id]")!=2:
        raise ValueError("unexpected PID direct access count")
    pids=pids.replace("cset->subsys[pids_cgrp_id]","PJX_CSET_CSS(cset, pids_cgrp_id)")
    if pids.count("task_css(task, pids_cgrp_id)")!=3:
        raise ValueError("unexpected PID task css access count")
    pids=pids.replace("task_css(task, pids_cgrp_id)",
                     "PJX_CSET_CSS(task_css_set(task), pids_cgrp_id)")
    if pids.count("task_css_check(current, pids_cgrp_id, true)")!=2:
        raise ValueError("unexpected PID fork css access count")
    pids=pids.replace("task_css_check(current, pids_cgrp_id, true)",
                      "PJX_CSET_CSS(task_css_set_check(current, true), pids_cgrp_id)")
    # Only the intentionally retained legacy memcmp/memcpy are allowed.
    # Remove comments first; catch unconverted indexed member access.
    code=re.sub(r"/\*.*?\*/|//[^\n]*","",core,flags=re.S)
    if re.search(r"(?:->|\.)\s*(?:subsys|e_csets|e_cset_node)\s*\[",code):
        raise ValueError("unconverted core array access")
    if re.search(r"e_cset_node\s*\[",code):
        raise ValueError("unconverted list member offset")
    return dict(zip(PATHS,(defs,subsys,internal,core,v1,pids)))

def external_inventory(root):
    """Report potential users outside transformed sources; not runtime proof."""
    result = []
    direct = re.compile(r"\bCGROUP_SUBSYS_COUNT\b|\bpids_cgrp_id\b|\be_cset_node\b|\be_csets\b")
    css = re.compile(r"(?:->|\.)\s*subsys\s*\[")
    generic = re.compile(r"\b(?:task_css(?:_check|_is_root)?|task_get_css|task_cgroup|for_each_subsys)\s*\(")
    excluded = set(PATHS)
    for folder, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in (".git", "out"))
        for name in sorted(names):
            if not name.endswith((".c", ".h")):
                continue
            p = Path(folder)/name
            rel = p.relative_to(root).as_posix()
            if rel in excluded or p.is_symlink():
                continue
            for lineno, line in enumerate(p.read_text(errors="replace").splitlines(),1):
                if direct.search(line) or generic.search(line) or (css.search(line) and
                    re.search(r"cset|css_set|cgrp|cgroup",line)):
                    result.append({"file":rel,"line":lineno,"source":line.strip()})
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("--inventory",type=Path)
    a=p.parse_args()
    if a.inventory:
        a.inventory.write_text(json.dumps(external_inventory(a.root),indent=2)+"\n")
    result=transform({n:(a.root/n).read_text() for n in PATHS})
    for n,s in result.items():
        (a.root/n).write_text(s)
    print("PJX110 PID private-controller source anchors passed; runtime remains unverified")

if __name__=="__main__":
    main()
