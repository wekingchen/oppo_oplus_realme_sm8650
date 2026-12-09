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
static DEFINE_RAW_SPINLOCK(pjx110_load_lock);
static unsigned long pjx110_load_jiffy;
static bool pjx110_load_sampled;
static unsigned int pjx110_load_state;
static DEFINE_RAW_SPINLOCK(pjx110_round_lock);
static struct pjx110_round pjx110_rounds;
static DEFINE_PER_CPU(struct pjx110_pcp_budget,pjx110_pcp_budget);
static void init_dsq(struct scx_dispatch_q *dsq, u64 dsq_id);
static bool consume_dispatch_q(struct rq *rq, struct rq_flags *rf,
                               struct scx_dispatch_q *dsq);

static int __init pjx110_native_param(char *value)
{
    return kstrtobool(value, &pjx110_requested);
}
early_param("pjx110.native_dsq", pjx110_native_param);

static bool pjx110_vendor_ready(void)
{
    return atomic_read(&ext_module_loaded) &&
           trace_android_vh_get_util_enabled() &&
           trace_android_vh_scx_cpu_exclusive_enabled() &&
           trace_android_vh_scx_consume_dsq_allowed_enabled();
}

/* Provider removal is not a valid steady-state native configuration.
 * Tracepoint registration state and the stock readiness flag are checked
 * together. Use the common asynchronous error exit (irq_work -> helper)
 * rather than waiting for the teardown from inside an rq-locked tick.
 * Do not trigger this for BPF or during native enable/disable transitions. */
static bool pjx110_provider_failed(void)
{
    if (READ_ONCE(pjx110_owner)!=PJX_OWNER_NATIVE ||
        scx_ops_enable_state()!=SCX_OPS_ENABLED ||
        pjx110_vendor_ready())
        return false;
    scx_ops_error("pjx110: native vendor callback provider unavailable");
    return true;
}

static bool pjx110_active(void)
{
    return READ_ONCE(pjx110_owner)==PJX_OWNER_NATIVE &&
           pjx110_requested && pjx110_topology_ok &&
           scx_ops_enable_state()==SCX_OPS_ENABLED &&
           atomic_read(&scx_exit_type)==SCX_EXIT_NONE &&
           pjx110_vendor_ready() &&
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
    if (!p->scx)
        return &scx_dsq_global;
    p->scx->gdsq_idx=-1;
    if (!pjx110_active())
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
    if (!atomic_read(&ext_module_loaded) || !trace_android_vh_get_util_enabled() ||
        (p ? cpu!=-1 : (!ops_cpu_valid(cpu) || !cpu_active(cpu))))
        return false;
    trace_android_vh_get_util(cpu,p,&val);
    if (val==~0ULL) return false;
    *out=val;
    return true;
}

/* Exactly one sampling attempt per jiffy across CPUs. No workqueue can
 * outlive disable, and no blocking lock is acquired under rq lock.
 * The stock module's CPU get_util callback is a read of per-CPU WALT data.
 * Sample only active CPUs, require a complete nonempty group and recheck
 * its active membership; no lockless writes to the exported masks.
 */
static bool pjx110_group_load(const struct cpumask *group,u64 *out)
{
    cpumask_t active;
    u64 max_load=0,raw,percent;
    int cpu;
    cpumask_and(&active,group,cpu_active_mask);
    if (cpumask_empty(&active)) return false;
    for_each_cpu(cpu,&active) {
        if (!pjx110_util(cpu,NULL,&raw) ||
            !pjx110_percent(raw,arch_scale_cpu_capacity(cpu),&percent))
            return false;
        if (percent>max_load) max_load=percent;
    }
    for_each_cpu(cpu,group)
        if (cpumask_test_cpu(cpu,&active)!=cpu_active(cpu)) return false;
    *out=max_load;
    return true;
}

static void pjx110_sample_load(void)
{
    unsigned long flags,now=jiffies;
    u64 little=0,big=0,partial=0;
    bool valid;
    if (!pjx110_active()) return;
    if (!raw_spin_trylock_irqsave(&pjx110_load_lock,flags)) return;
    if (pjx110_load_sampled && pjx110_load_jiffy==now) goto out;
    pjx110_load_sampled=true;
    WRITE_ONCE(pjx110_load_jiffy,now);
    valid=pjx110_group_load(iso_masks.little,&little) &&
          pjx110_group_load(iso_masks.big,&big) &&
          pjx110_group_load(iso_masks.partial,&partial) &&
          pjx110_active();
    WRITE_ONCE(pjx110_load_state,pjx110_load_step(
               READ_ONCE(pjx110_load_state),valid,little,big,partial));
out:
    raw_spin_unlock_irqrestore(&pjx110_load_lock,flags);
}

/* Invoked only before task activation or after the existing disable path
 * has switched tasks away and synchronized in-flight calls. */
static void pjx110_reset_load(void)
{
    unsigned long flags;
    raw_spin_lock_irqsave(&pjx110_load_lock,flags);
    pjx110_load_sampled=false;
    WRITE_ONCE(pjx110_load_state,0);
    raw_spin_unlock_irqrestore(&pjx110_load_lock,flags);
}

/* Reset only with native queues quiescent, or after SCX disable has
 * drained all task callbacks. Keep all state outside stock ABI structs. */
static void pjx110_reset_rounds(void)
{
    unsigned long flags;
    int cpu;
    raw_spin_lock_irqsave(&pjx110_round_lock,flags);
    pjx110_round_init(&pjx110_rounds);
    for_each_possible_cpu(cpu)
        pjx110_pcp_init(&per_cpu(pjx110_pcp_budget,cpu));
    raw_spin_unlock_irqrestore(&pjx110_round_lock,flags);
}

/* update_curr_scx owns the rq lock and provides actual runtime delta.
 * Charge the dispatch origin, not the CPU's cluster or time spent waiting.
 * A migration to local_norefill preserves that origin. A fresh bypass
 * enqueue resets it in do_enqueue_task(). */
static void pjx110_account_runtime(struct rq *rq,struct task_struct *p,u64 delta)
{
    unsigned long flags;
    int idx=p->scx->gdsq_idx;
    bool exhausted=false;
    struct pjx110_pcp_budget *b;
    if (!delta || !pjx110_active() || idx<5 ||
        idx>=PJX110_GLOBAL_COUNT+nr_cpu_ids) return;
    raw_spin_lock_irqsave(&pjx110_round_lock,flags);
    if (idx<PJX110_GLOBAL_COUNT) {
        exhausted=pjx110_round_account(&pjx110_rounds,idx,delta);
    } else {
        /* Execution is on the consuming CPU; do not charge a stale
         * offline originating PCP after an affinity migration. */
        b=&per_cpu(pjx110_pcp_budget,cpu_of(rq));
        exhausted=pjx110_pcp_account(b,delta);
    }
    raw_spin_unlock_irqrestore(&pjx110_round_lock,flags);
    if (exhausted)
        p->scx->slice=0;
}

/* Selection-time snapshot: the stock idle eligibility is dynamic, the
 * factory group masks are not. Stale/missing utilization closes rescue.
 * This is a preference for direct idle dispatch, not a hard affinity mask. */
static unsigned int pjx110_current_load(void)
{
    unsigned long flags;
    unsigned int load=0;
    /* Readers may already hold an rq lock (or panic snapshot lock).
     * Do not wait for the sampler or mix its timestamp with old state. */
    if (!raw_spin_trylock_irqsave(&pjx110_load_lock,flags))
        return 0;
    if (pjx110_load_sampled &&
        !time_after(jiffies,pjx110_load_jiffy+2))
        load=pjx110_load_state;
    raw_spin_unlock_irqrestore(&pjx110_load_lock,flags);
    return load;
}

static void pjx110_idle_candidates(struct task_struct *p,cpumask_t *out)
{
    unsigned int load=pjx110_current_load();
    int cpu;
    cpumask_and(out,p->cpus_ptr,cpu_active_mask);
    if (!pjx110_active() || p->nr_cpus_allowed==1 ||
        is_migration_disabled(p)) return;
    for_each_cpu(cpu,out)
        if (!pjx110_idle_candidate(load,pjx110_cpu_class(cpu)))
            cpumask_clear_cpu(cpu,out);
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
    /* The bridge's misfit preference must not strand a runnable task
     * when its alternate CPUs remain busy. Use the actual task age,
     * not a cached queue-head timeout. The caller still enforces
     * affinity/migration rules and the dispatch-level vendor veto. */
    if (time_after_eq(jiffies,(unsigned long)p->scx->runnable_at+
                      msecs_to_jiffies(pjx110_deadline_ms[i])))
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

static bool pjx110_range_expired(struct rq *rq,struct rq_flags *rf,int first,int end)
{
    int i;
    for (i=first;i<end;i++)
        if (READ_ONCE(pjx110_gdsqs[i].nr) &&
            pjx110_expired(&pjx110_gdsqs[i],pjx110_deadline_ms[i]) &&
            consume_dispatch_q(rq,rf,&pjx110_gdsqs[i])) return true;
    return false;
}

static bool pjx110_range(struct rq *rq,struct rq_flags *rf,int first,int end)
{
    int i;
    /* Expired queues first, then normal order; preserve existing task migration
     * synchronization via consume_dispatch_q. No invented BPF queue mapping.
     */
    if (pjx110_range_expired(rq,rf,first,end)) return true;
    for (i=first;i<end;i++)
        if (READ_ONCE(pjx110_gdsqs[i].nr) &&
            consume_dispatch_q(rq,rf,&pjx110_gdsqs[i])) return true;
    return false;
}

/* Nonperiod policy follows the stock two-group cursor and measured
 * runtime quotas, but uses an explicitly conservative diagnostic PCP
 * epoch. No extra lock is held across consume_dispatch_q, which may
 * release rq locks during migration. Snapshot/recheck avoids stale
 * scan results overwriting a newer accounting decision. */
static bool pjx110_nonperiod(struct rq *rq,struct rq_flags *rf,unsigned int group)
{
    unsigned long flags;
    unsigned int start,idx,n,first=pjx110_round_first(group),
        end=pjx110_round_end(group);
    u64 seq, revision;
    struct pjx110_pcp_budget *b=&per_cpu(pjx110_pcp_budget,cpu_of(rq));
    struct scx_dispatch_q *pcp=&per_cpu(pjx110_pcp,cpu_of(rq));
    bool due,success;
    raw_spin_lock_irqsave(&pjx110_round_lock,flags);
    start=pjx110_rounds.cursor[group];
    seq=pjx110_rounds.sequence[group];
    pjx110_pcp_observe(b,group,seq);
    due=b->due;
    revision=b->revision;
    raw_spin_unlock_irqrestore(&pjx110_round_lock,flags);
    if (due) {
        if (READ_ONCE(pcp->nr) && consume_dispatch_q(rq,rf,pcp))
            return true;
        raw_spin_lock_irqsave(&pjx110_round_lock,flags);
        pjx110_pcp_skip(b,revision);
        raw_spin_unlock_irqrestore(&pjx110_round_lock,flags);
    }
    /* Expired work retains precedence (stock timeout-first path). */
    if (start<first || start>=end) start=first;
    for (n=0,idx=start;n<end-first;n++,idx=pjx110_round_next(idx,group))
        if (READ_ONCE(pjx110_gdsqs[idx].nr) &&
            pjx110_expired(&pjx110_gdsqs[idx],pjx110_deadline_ms[idx]) &&
            consume_dispatch_q(rq,rf,&pjx110_gdsqs[idx])) return true;
    for (n=0,idx=start;n<end-first;n++,idx=pjx110_round_next(idx,group)) {
        success=READ_ONCE(pjx110_gdsqs[idx].nr) &&
                consume_dispatch_q(rq,rf,&pjx110_gdsqs[idx]);
        raw_spin_lock_irqsave(&pjx110_round_lock,flags);
        if (pjx110_rounds.cursor[group]==idx &&
            pjx110_rounds.sequence[group]==seq && !success)
            pjx110_round_advance(&pjx110_rounds,group);
        raw_spin_unlock_irqrestore(&pjx110_round_lock,flags);
        if (success) return true;
    }
    return false;
}

static bool pjx110_consume(struct rq *rq,struct rq_flags *rf)
{
    int cpu=cpu_of(rq),i,period=1,nonperiod=1;
    unsigned int load;
    enum pjx110_class cls;
    enum pjx110_dispatch_mode mode;
    struct scx_dispatch_q *pcp=&per_cpu(pjx110_pcp,cpu);
    if (!pjx110_requested || !pjx110_topology_ok)
        return false;
    if (!pjx110_active())
        goto drain;
    trace_android_vh_scx_consume_dsq_allowed(rq,rf,0,&period);
    trace_android_vh_scx_consume_dsq_allowed(rq,rf,1,&nonperiod);
    cls=pjx110_cpu_class(cpu);
    load=pjx110_current_load();
    mode=pjx110_global_mode(load,cls);
    /* Provider registration or owner state can change between checks.
     * Do not treat the initialized permission values as live policy
     * after provider loss. Start the normal asynchronous exit and
     * drain residual queues without relying on the missing provider. */
    if (!pjx110_active())
        goto drain;
    /* A task enqueued to a PCP can later gain affinity to another CPU.
     * Attempt expired PCP work after provider checks. The common consumer
     * enforces affinity and migration rules. */
    if (mode!=PJX_DISPATCH_NONE)
        for_each_possible_cpu(i)
            if (i!=cpu && READ_ONCE(per_cpu(pjx110_pcp,i).nr) &&
                pjx110_expired(&per_cpu(pjx110_pcp,i),PJX110_PCP_DEADLINE_MS) &&
                consume_dispatch_q(rq,rf,&per_cpu(pjx110_pcp,i))) return true;
    if (READ_ONCE(pcp->nr) &&
        (mode!=PJX_DISPATCH_NORMAL || pjx110_expired(pcp,PJX110_PCP_DEADLINE_MS)) &&
        consume_dispatch_q(rq,rf,pcp)) return true;
    if (mode==PJX_DISPATCH_OVERDUE) {
        /* Closed or stale reserve: keep overdue progress, but do not
         * advance normal quota cursors for a CPU not in rescue mode. */
        if (period==1 && pjx110_range_expired(rq,rf,0,PJX110_PERIOD_END)) return true;
        if (nonperiod==1 && pjx110_range_expired(rq,rf,PJX110_PERIOD_END,
                                               PJX110_GLOBAL_COUNT)) return true;
    }
    if (mode==PJX_DISPATCH_NORMAL) {
        if (period==1 && pjx110_range(rq,rf,0,PJX110_PERIOD_END)) return true;
        if (nonperiod==1) {
            /* Prefer requested rescue direction; retain other-group progress. */
            if (pjx110_prefer_little(load,cls)) {
                if (pjx110_nonperiod(rq,rf,1) || pjx110_nonperiod(rq,rf,0)) return true;
            } else {
                if (pjx110_nonperiod(rq,rf,0) || pjx110_nonperiod(rq,rf,1)) return true;
            }
        }
    }
    if (READ_ONCE(pcp->nr) && consume_dispatch_q(rq,rf,pcp)) return true;
    /* Idle fallback also checks an online origin with changed affinity.
     * No foreign PCP work on exclusive/invalid CPUs except during drain. */
    if (mode!=PJX_DISPATCH_NORMAL) return false;
    for_each_possible_cpu(i)
        if (i!=cpu && READ_ONCE(per_cpu(pjx110_pcp,i).nr) &&
            consume_dispatch_q(rq,rf,&per_cpu(pjx110_pcp,i))) return true;
    return false;
drain:
    pjx110_provider_failed();
    /* Progress on disable/provider loss; the common DSQ consumer still
     * enforces affinity. No vendor veto on residual queues in drain. */
    if (pjx110_range(rq,rf,0,PJX110_GLOBAL_COUNT)) return true;
    for_each_possible_cpu(i)
        if (READ_ONCE(per_cpu(pjx110_pcp,i).nr) &&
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
    misc.parctrl_high_ratio=PJX110_BIG_HIGH;
    misc.parctrl_low_ratio=PJX110_BIG_LOW;
    misc.parctrl_high_ratio_l=PJX110_LITTLE_HIGH;
    misc.parctrl_low_ratio_l=PJX110_LITTLE_LOW;
    misc.isoctrl_high_ratio=PJX110_PARTIAL_HIGH;
    misc.isoctrl_low_ratio=PJX110_PARTIAL_LOW;
    /* Record actual eligibility state used by direct idle selection.
     * No claim that all stock isolation/rescue dispatch rules are ported. */
    {
        unsigned int load=pjx110_current_load();
        if (load&PJX110_LOAD_VALID) {
            misc.partial_enable=!!(load&PJX110_LOAD_RESCUE);
            misc.isolate_ctrl=!!(load&PJX110_LOAD_ISOLATE);
        }
    }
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
