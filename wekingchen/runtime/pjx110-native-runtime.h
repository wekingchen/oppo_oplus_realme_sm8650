/* SPDX-License-Identifier: GPL-2.0-only */
/* Included by the fixed common ext.c, after ops_cpu_valid().
 * Experimental native DSQ adapter; not a full replacement for stock HMBIRD.
 * Normal SLIM/BPF policy stays intact. The new routing is OFF by default,
 * requires an explicit diagnostic boot flag, exact PJX110 topology, vendor
 * readiness and no BPF enqueue/dispatch owner. Never ship as a flashable build.
 */
#include <linux/panic_notifier.h>
#include <linux/mm.h>
#include <linux/cgroup.h>
#include "pjx110-native-policy.h"
#include "pjx110-minidump-record.h"

struct scx_iso_masks iso_masks;
EXPORT_SYMBOL_GPL(iso_masks);
static_assert(sizeof(struct scx_iso_masks)==40);

static struct scx_dispatch_q pjx110_gdsqs[PJX110_GLOBAL_COUNT];
static DEFINE_PER_CPU(struct scx_dispatch_q, pjx110_pcp);
enum pjx110_owner { PJX_OWNER_NONE, PJX_OWNER_BPF, PJX_OWNER_NATIVE };
/* Outer control mutex serializes registration and userspace commands.
 * The asynchronous disable worker must NEVER take this mutex. */
static DEFINE_MUTEX(pjx110_control_lock);
static enum pjx110_owner pjx110_owner;
static bool pjx110_requested __ro_after_init;
static bool pjx110_topology_ok __ro_after_init;
static struct md_info_t *pjx110_md;
static DEFINE_RAW_SPINLOCK(pjx110_md_lock);
static int pjx110_switch_state;
static void init_dsq(struct scx_dispatch_q *dsq, u64 dsq_id);
static bool consume_dispatch_q(struct rq *rq, struct rq_flags *rf,
                               struct scx_dispatch_q *dsq);

static int __init pjx110_native_param(char *value)
{
    return kstrtobool(value, &pjx110_requested);
}
early_param("pjx110.native_dsq", pjx110_native_param);

static bool pjx110_active(void)
{
    return READ_ONCE(pjx110_owner)==PJX_OWNER_NATIVE &&
           pjx110_requested && pjx110_topology_ok &&
           scx_ops_enable_state()==SCX_OPS_ENABLED &&
           atomic_read(&ext_module_loaded) &&
           !SCX_HAS_OP(enqueue) && !SCX_HAS_OP(dispatch);
}

static void __init pjx110_init_queues(void)
{
    int i, cpu;
    /* Built-in layout is proven only for NR_CPUS=32, !OFFSTACK, CPU 0..7. */
    cpumask_clear(iso_masks.ex_free);
    cpumask_clear(iso_masks.exclusive);
    cpumask_clear(iso_masks.partial);
    cpumask_clear(iso_masks.big);
    cpumask_clear(iso_masks.little);
    pjx110_topology_ok = num_possible_cpus()==8 && nr_cpu_ids==8;
    for_each_possible_cpu(cpu) {
        if (cpu>=8) pjx110_topology_ok=false;
    }
    if (pjx110_topology_ok) {
        for (cpu=0;cpu<8;cpu++) {
            unsigned long bit=1UL<<cpu;
            if (PJX110_MASK_LITTLE & bit) cpumask_set_cpu(cpu,iso_masks.little);
            if (PJX110_MASK_BIG & bit) cpumask_set_cpu(cpu,iso_masks.big);
            if (PJX110_MASK_PARTIAL & bit) cpumask_set_cpu(cpu,iso_masks.partial);
            if (PJX110_MASK_EX_FREE & bit) cpumask_set_cpu(cpu,iso_masks.ex_free);
        }
    } else {
        pr_warn("pjx110: topology mismatch, native DSQ remains disabled\n");
    }
    for (i=0;i<PJX110_GLOBAL_COUNT;i++)
        init_dsq(&pjx110_gdsqs[i], SCX_DSQ_FLAG_BUILTIN | (PJX110_DSQ_BASE+i));
    for_each_possible_cpu(cpu)
        init_dsq(&per_cpu(pjx110_pcp,cpu),SCX_DSQ_FLAG_BUILTIN | (PJX110_PCP_BASE+cpu));
#ifdef CONFIG_CGROUP_SCHED
    root_task_group.scx_deadline_idx=PJX110_DEFAULT_IDX;
#endif
}

#ifdef CONFIG_CGROUP_SCHED
/* Called during existing cpu cgroup online, not in the rq hot path.
 * Nested groups inherit the level-one stock classification.
 */
void pjx110_tg_online(struct task_group *tg)
{
    struct cgroup *cg = tg->css.cgroup;
    char name[64];
    int idx = PJX110_DEFAULT_IDX;
    if (cg && cg->level>0) {
        cg=cgroup_ancestor(cg,1);
        if (cg && cgroup_name(cg,name,sizeof(name))>=0)
            idx=pjx110_group_index(name);
    }
    WRITE_ONCE(tg->scx_deadline_idx,idx);
}
#endif

static struct scx_dispatch_q *pjx110_task_dsq(struct task_struct *p)
{
    int idx, group=PJX110_DEFAULT_IDX, cpu=-1;
    bool pinned;
    if (!pjx110_active() || !p->scx)
        return &scx_dsq_global;
    pinned=p->nr_cpus_allowed==1 || is_migration_disabled(p);
    if (pinned)
        cpu=is_migration_disabled(p) ? task_cpu(p) : cpumask_first(p->cpus_ptr);
#ifdef CONFIG_CGROUP_SCHED
    if (p->sched_task_group && p->sched_task_group->css.cgroup)
        group=READ_ONCE(p->sched_task_group->scx_deadline_idx);
#endif
    idx=pjx110_task_index(p->prio,READ_ONCE(p->scx->sched_prop),
                          READ_ONCE(p->scx->top_task_prop),group,pinned,cpu);
    if (pinned) {
        if (!ops_cpu_valid(cpu) || idx<0)
            return &scx_dsq_global;
        p->scx->gdsq_idx=idx;
        return &per_cpu(pjx110_pcp,cpu);
    }
    if (idx<0 || idx>=PJX110_GLOBAL_COUNT)
        return &scx_dsq_global;
    p->scx->gdsq_idx=idx;
    return &pjx110_gdsqs[idx];
}

enum pjx110_class { PJX_LITTLE, PJX_BIG, PJX_PARTIAL, PJX_EXCLUSIVE,
                    PJX_EX_FREE, PJX_INVALID };

static enum pjx110_class pjx110_cpu_class(int cpu)
{
    int exclusive=0;
    if (!ops_cpu_valid(cpu) || !cpu_active(cpu))
        return PJX_INVALID;
    trace_android_vh_scx_cpu_exclusive(cpu,&exclusive);
    if (exclusive) return PJX_EXCLUSIVE;
    if (cpumask_test_cpu(cpu,iso_masks.little)) return PJX_LITTLE;
    if (cpumask_test_cpu(cpu,iso_masks.big)) return PJX_BIG;
    if (cpumask_test_cpu(cpu,iso_masks.partial)) return PJX_PARTIAL;
    if (cpumask_test_cpu(cpu,iso_masks.exclusive)) return PJX_EXCLUSIVE;
    if (cpumask_test_cpu(cpu,iso_masks.ex_free)) return PJX_EX_FREE;
    return PJX_INVALID;
}

/* Callback-owned WALT data only, never reinterpret the vendor task bytes.
 * Stock calls (-1, task) for task utilization, (cpu, NULL) for CPU load.
 */
static bool pjx110_util(int cpu, struct task_struct *p,u64 *out)
{
    u64 val=~0ULL;
    if (!atomic_read(&ext_module_loaded) ||
        (p ? cpu!=-1 : (!ops_cpu_valid(cpu) || !cpu_active(cpu))))
        return false;
    trace_android_vh_get_util(cpu,p,&val);
    if (val==~0ULL) return false;
    *out=val;
    return true;
}

static bool pjx110_misfit(struct rq *rq,struct task_struct *p,
                          struct scx_dispatch_q *dsq)
{
    u64 util;
    int i,cpu;
    if (!pjx110_active() ||
        !cpumask_test_cpu(cpu_of(rq),iso_masks.little))
        return false;
    /* Pointer equality, not unrelated BPF DSQ IDs. */
    for (i=0;i<PJX110_GLOBAL_COUNT;i++)
        if (dsq==&pjx110_gdsqs[i]) break;
    if (!pjx110_misfit_index(i) ||
        !pjx110_util(-1,p,&util) || util<=PJX110_MISFIT_UTIL)
        return false;
    /* Conservative bridge: do not strand a task restricted to LITTLE. */
    for_each_cpu_and(cpu,p->cpus_ptr,cpu_active_mask)
        if (!cpumask_test_cpu(cpu,iso_masks.little) &&
            !is_migration_disabled(p))
            return true;
    return false;
}

/* Timeout uses oldest FIFO or priority-tree head under existing DSQ lock.
 * This is a real age check; the original round/quota policy is not ported.
 */
static bool pjx110_expired(struct scx_dispatch_q *dsq,unsigned int ms)
{
    unsigned long flags;
    struct sched_ext_entity *e=NULL;
    bool expired=false;
    raw_spin_lock_irqsave(&dsq->lock,flags);
    if (!list_empty(&dsq->fifo))
        e=list_first_entry(&dsq->fifo,struct sched_ext_entity,dsq_node.fifo);
    else if (rb_first_cached(&dsq->priq))
        e=container_of(rb_first_cached(&dsq->priq),struct sched_ext_entity,dsq_node.priq);
    if (e && time_after(jiffies,(unsigned long)e->runnable_at+msecs_to_jiffies(ms)))
        expired=true;
    dsq->is_timeout=expired;
    raw_spin_unlock_irqrestore(&dsq->lock,flags);
    return expired;
}

static bool pjx110_range(struct rq *rq,struct rq_flags *rf,int first,int end)
{
    int i;
    /* Expired queues first, then normal order; preserve existing task migration
     * synchronization via consume_dispatch_q. No invented BPF queue mapping.
     */
    for (i=first;i<end;i++)
        if (READ_ONCE(pjx110_gdsqs[i].nr) &&
            pjx110_expired(&pjx110_gdsqs[i],pjx110_deadline_ms[i]) &&
            consume_dispatch_q(rq,rf,&pjx110_gdsqs[i])) return true;
    for (i=first;i<end;i++)
        if (READ_ONCE(pjx110_gdsqs[i].nr) &&
            consume_dispatch_q(rq,rf,&pjx110_gdsqs[i])) return true;
    return false;
}

static bool pjx110_consume(struct rq *rq,struct rq_flags *rf)
{
    int cpu=cpu_of(rq),i,period=1,nonperiod=1;
    enum pjx110_class cls;
    struct scx_dispatch_q *pcp=&per_cpu(pjx110_pcp,cpu);
    if (!pjx110_requested || !pjx110_topology_ok)
        return false;
    if (!pjx110_active()) {
        /* Forward progress on disable/provider loss; do not apply vendor veto
         * to residual queues when native policy is no longer active. */
        if (pjx110_range(rq,rf,0,PJX110_GLOBAL_COUNT)) return true;
        for_each_possible_cpu(i)
            if (READ_ONCE(per_cpu(pjx110_pcp,i).nr) &&
                consume_dispatch_q(rq,rf,&per_cpu(pjx110_pcp,i))) return true;
        return false;
    }
    cls=pjx110_cpu_class(cpu);
    trace_android_vh_scx_consume_dsq_allowed(rq,rf,0,&period);
    trace_android_vh_scx_consume_dsq_allowed(rq,rf,1,&nonperiod);
    if (READ_ONCE(pcp->nr) &&
        (cls==PJX_EXCLUSIVE || pjx110_expired(pcp,PJX110_PCP_DEADLINE_MS)) &&
        consume_dispatch_q(rq,rf,pcp)) return true;
    if (cls!=PJX_EXCLUSIVE && cls!=PJX_INVALID) {
        if (period==1 && pjx110_range(rq,rf,0,PJX110_PERIOD_END)) return true;
        if (nonperiod==1) {
            /* Conservative experimental nonperiod ordering. The stock
             * dynamic cluster rescue and round/quota state are NOT restored.
             * Prefer stock cluster order but retain eligible cross-cluster
             * progress; do not invent a load-control decision. */
            if (cls==PJX_LITTLE) {
                if (pjx110_range(rq,rf,8,10) || pjx110_range(rq,rf,5,8)) return true;
            } else {
                if (pjx110_range(rq,rf,5,8) || pjx110_range(rq,rf,8,10)) return true;
            }
        }
    }
    if (READ_ONCE(pcp->nr) && consume_dispatch_q(rq,rf,pcp)) return true;
    /* An offline PCP can contain work whose affinity changed. Existing
     * consume_dispatch_q still enforces migration and affinity rules. */
    for_each_possible_cpu(i)
        if (i!=cpu && !cpu_active(i) && READ_ONCE(per_cpu(pjx110_pcp,i).nr) &&
            consume_dispatch_q(rq,rf,&per_cpu(pjx110_pcp,i))) return true;
    return false;
}

/* Page-backed real Minidump data; the stock getter returns 4096 bytes, not
 * sizeof(md_info_t). No fake allocation/empty interface. Data not yet
 * implemented by this experimental adapter is explicitly unavailable (~0).
 */
void scx_get_md_info(unsigned long *vaddr,unsigned long *size)
{
    unsigned long addr=(unsigned long)READ_ONCE(pjx110_md);
    *vaddr=addr;
    *size=addr ? PJX110_MD_BYTES : 0;
}
EXPORT_SYMBOL_GPL(scx_get_md_info);

static void pjx110_md_record_switch(bool success,bool enabled,unsigned long reason)
{
    unsigned long flags;
    struct hmbird_switch_t rec={
        .switch_at=jiffies,.is_success=success,.end_state=enabled?4:0,.switch_reason=reason
    };
    if (!pjx110_md) return;
    raw_spin_lock_irqsave(&pjx110_md_lock,flags);
    WRITE_ONCE(pjx110_switch_state,enabled?4:0);
    pjx110_md_switch(pjx110_md,&rec);
    raw_spin_unlock_irqrestore(&pjx110_md_lock,flags);
}

static void pjx110_md_record_error(unsigned int id)
{
    unsigned long flags;
    /* Error reporting must not deadlock if interrupted during recording. */
    if (!pjx110_md || !raw_spin_trylock_irqsave(&pjx110_md_lock,flags)) return;
    pjx110_md_exception(pjx110_md,id,jiffies);
    raw_spin_unlock_irqrestore(&pjx110_md_lock,flags);
}

static int pjx110_panic(struct notifier_block *nb,unsigned long action,void *unused)
{
    u64 q[PJX110_GLOBAL_COUNT]={0},r[PJX110_MD_CPU_SLOTS]={0},
        scx[PJX110_MD_CPU_SLOTS]={0};
    struct snap_misc_t misc;
    unsigned long flags,qflags;
    int i,cpu;
    if (!pjx110_md || !raw_spin_trylock_irqsave(&pjx110_md_lock,flags))
        return NOTIFY_DONE;
    for_each_possible_cpu(cpu) {
        struct rq *rq=cpu_rq(cpu);
        if (cpu>=PJX110_MD_CPU_SLOTS) continue;
        r[cpu]=READ_ONCE(rq->nr_running);
        scx[cpu]=rq->scx ? READ_ONCE(rq->scx->nr_running) : ~0ULL;
    }
    for (i=0;i<PJX110_GLOBAL_COUNT;i++) {
        struct scx_dispatch_q *dsq=&pjx110_gdsqs[i];
        struct sched_ext_entity *e=NULL;
        /* Never block on a lock possibly owned by a stopped CPU in panic. */
        if (!raw_spin_trylock_irqsave(&dsq->lock,qflags)) {
            q[i]=~0ULL;
            continue;
        }
        if (!list_empty(&dsq->fifo))
            e=list_first_entry(&dsq->fifo,struct sched_ext_entity,dsq_node.fifo);
        else if (rb_first_cached(&dsq->priq))
            e=container_of(rb_first_cached(&dsq->priq),struct sched_ext_entity,dsq_node.priq);
        if (e) q[i]=READ_ONCE(e->runnable_at);
        raw_spin_unlock_irqrestore(&dsq->lock,qflags);
    }
    memset(&misc,0xff,sizeof(misc));
    misc.scx_enabled=atomic_read(&__scx_ops_enabled);
    misc.curr_ss=READ_ONCE(pjx110_switch_state);
    misc.scx_ops_enable_state_var=scx_ops_enable_state();
    misc.non_ext_task=atomic_read(&non_ext_task);
    misc.misfit_ds=PJX110_MISFIT_UTIL;
    misc.snap_jiffies=jiffies;
    misc.snap_time=sched_clock();
    pjx110_md_snapshot(pjx110_md,q,PJX110_GLOBAL_COUNT,r,scx,PJX110_MD_CPU_SLOTS,&misc);
    raw_spin_unlock_irqrestore(&pjx110_md_lock,flags);
    return NOTIFY_DONE;
}
static struct notifier_block pjx110_panic_nb={
    .notifier_call=pjx110_panic,.priority=INT_MIN+1
};
static void __init pjx110_init_md(void)
{
    struct md_info_t *md;
    BUILD_BUG_ON(PAGE_SIZE<PJX110_MD_BYTES);
    md=(struct md_info_t *)get_zeroed_page(GFP_KERNEL);
    if (!md) {
        pr_err("pjx110: minidump page allocation failed\n");
        return;
    }
    if (!pjx110_md_init(md,1,PJX110_MD_VERSION,num_possible_cpus(),nr_cpu_ids)) {
        free_page((unsigned long)md);
        pr_err("pjx110: unsupported minidump CPU layout\n");
        return;
    }
    WRITE_ONCE(pjx110_md,md);
    if (atomic_notifier_chain_register(&panic_notifier_list,&pjx110_panic_nb)) {
        WRITE_ONCE(pjx110_md,NULL);
        free_page((unsigned long)md);
        pr_err("pjx110: minidump panic notifier registration failed\n");
    }
}
