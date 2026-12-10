/* SPDX-License-Identifier: GPL-2.0-only */
/* Classification constants recovered from the matching PJX110 stock Image.
 * This is the pure classification component of the experimental native DSQ
 * adapter. It is NOT a reconstruction of the stock rescue / quota policy.
 */
#ifndef PJX110_NATIVE_POLICY_H
#define PJX110_NATIVE_POLICY_H
#ifdef __KERNEL__
#include <linux/string.h>
#else
#include <string.h>
#endif
#define PJX110_GLOBAL_COUNT 10
#define PJX110_PERIOD_END 5
#define PJX110_DSQ_BASE 3
#define PJX110_PCP_BASE 13
#define PJX110_DEFAULT_IDX 8
#define PJX110_MD_VERSION 0x0000302e302e3176ULL
#define PJX110_MD_BYTES 4096
#define PJX110_MISFIT_UTIL 90
/* Raw defaults directly read from stock Image .data 0x2076958..0x2076970. */
#define PJX110_BIG_HIGH 55
#define PJX110_BIG_LOW 40
#define PJX110_LITTLE_HIGH 65
#define PJX110_LITTLE_LOW 50
#define PJX110_PARTIAL_HIGH 75
#define PJX110_PARTIAL_LOW 60
#define PJX110_LOAD_VALID 1U
#define PJX110_LOAD_RESCUE 2U
#define PJX110_LOAD_LITTLE 4U
#define PJX110_LOAD_BIG 8U
#define PJX110_LOAD_ISOLATE 16U

/* Stock max utilization uses (vendor util * 100) / cpu_scale.
 * Do not turn missing or invalid samples into idle CPUs. */
static inline int pjx110_percent(unsigned long long raw,
                                 unsigned long cap, unsigned long long *out)
{
    if (!cap || raw > (~0ULL)/100 || !out) return 0;
    *out=(raw*100)/cap;
    return 1;
}

/* Reproduce the strict comparisons of partial_dynamic_ctrl:
 * > high opens rescue, both < low close it; equality retains state.
 * Rescue demand bits are the actual high comparisons, not latched.
 * Isolation is considered only while partial rescue is open.
 * Invalid/missing group samples explicitly invalidate policy. */
static inline unsigned int pjx110_load_step(unsigned int old,int valid,
                 unsigned long long little,unsigned long long big,
                 unsigned long long partial)
{
    unsigned int next=PJX110_LOAD_VALID;
    int l=little>PJX110_LITTLE_HIGH, b=big>PJX110_BIG_HIGH;
    int rescue=(old & PJX110_LOAD_VALID) && (old & PJX110_LOAD_RESCUE);
    int isolate=(old & PJX110_LOAD_VALID) && (old & PJX110_LOAD_ISOLATE);
    if (!valid) return 0;
    if (l || b) rescue=1;
    else if (little<PJX110_LITTLE_LOW && big<PJX110_BIG_LOW) rescue=0;
    if (rescue) {
        next |= PJX110_LOAD_RESCUE;
        if (l || b) {
            if (l) next |= PJX110_LOAD_LITTLE;
            if (b) next |= PJX110_LOAD_BIG;
        } else {
            /* Stock preserves last rescue direction until an over-high
             * group changes or both groups fall below low. */
            next |= old & (PJX110_LOAD_LITTLE|PJX110_LOAD_BIG);
        }
        if (partial>PJX110_PARTIAL_HIGH) isolate=1;
        else if (partial<PJX110_PARTIAL_LOW) isolate=0;
        if (isolate) next |= PJX110_LOAD_ISOLATE;
    }
    return next;
}
#define PJX110_MASK_EX_FREE 0x90UL
#define PJX110_MASK_EXCLUSIVE 0x00UL
#define PJX110_MASK_PARTIAL 0x60UL
#define PJX110_MASK_BIG 0x0cUL
#define PJX110_MASK_LITTLE 0x03UL

/* Stock isolate_ctrl=1 OPENS the ex_free reserve when partial is overloaded.
 * The five exported topology masks are not rewritten. In this diagnostic
 * adapter filter idle candidates at selection time, rather than racing
 * the common scheduler's idle-mask writers. Vendor-exclusive overrides
 * always take precedence. Fixed-affinity tasks bypass only this preference. */
static inline int pjx110_idle_candidate(unsigned int load,int cpu_class)
{
    switch (cpu_class) {
    case 0: case 1: return 1;
    case 2: return (load & (PJX110_LOAD_VALID|PJX110_LOAD_RESCUE))==
                   (PJX110_LOAD_VALID|PJX110_LOAD_RESCUE);
    case 4: return (load & (PJX110_LOAD_VALID|PJX110_LOAD_RESCUE|PJX110_LOAD_ISOLATE))==
                   (PJX110_LOAD_VALID|PJX110_LOAD_RESCUE|PJX110_LOAD_ISOLATE);
    default: return 0;
    }
}

/* Conservative dispatch preference, not stock hard isolation:
 * closed reserve CPUs may help overdue queues but not ordinary global
 * traffic. Local/pinned work is handled separately. Vendor permission
 * still gates each global queue category, including overdue work. */
enum pjx110_dispatch_mode { PJX_DISPATCH_NONE, PJX_DISPATCH_OVERDUE,
                            PJX_DISPATCH_NORMAL };
static inline enum pjx110_dispatch_mode pjx110_global_mode(unsigned int load,
                                                           int cpu_class)
{
    switch (cpu_class) {
    case 0: case 1: return PJX_DISPATCH_NORMAL;
    case 2: case 4:
        return pjx110_idle_candidate(load,cpu_class) ?
               PJX_DISPATCH_NORMAL : PJX_DISPATCH_OVERDUE;
    default: return PJX_DISPATCH_NONE;
    }
}

/* Prefer LITTLE's group on its own CPUs, or on a reserve CPU
 * when LITTLE alone requests rescue. Both-demand defaults to BIG-first,
 * with the other group still available. No stock equivalence claimed. */
static inline int pjx110_prefer_little(unsigned int load,int cpu_class)
{
    unsigned int demand=PJX110_LOAD_VALID|PJX110_LOAD_RESCUE|
                        PJX110_LOAD_LITTLE|PJX110_LOAD_BIG;
    if (cpu_class==0) return 1;
    return (cpu_class==2 || cpu_class==4) &&
           pjx110_global_mode(load,cpu_class)==PJX_DISPATCH_NORMAL &&
           (load&demand)==(PJX110_LOAD_VALID|PJX110_LOAD_RESCUE|PJX110_LOAD_LITTLE);
}

static const unsigned int pjx110_deadline_ms[PJX110_GLOBAL_COUNT] =
    {0, 1, 2, 4, 6, 8, 16, 32, 64, 128};
#define PJX110_PCP_DEADLINE_MS 20
/* Direct stock Image dsq_quota[10] at 0x105d760, in ns.
 * PCP limit: update_dsq_idx immediate at 0x30be9c..0x30bea4. */
static const unsigned long long pjx110_quota_ns[PJX110_GLOBAL_COUNT] =
    {0,0,0,0,0,32000000ULL,20000000ULL,14000000ULL,8000000ULL,6000000ULL};
#define PJX110_PCP_QUOTA_NS 3000000ULL
struct pjx110_round {
    unsigned int cursor[2];
    unsigned long long used[PJX110_GLOBAL_COUNT];
    unsigned long long sequence[2];
};
static inline unsigned int pjx110_round_first(unsigned int group)
{
    return group ? 8 : 5;
}
static inline unsigned int pjx110_round_end(unsigned int group)
{
    return group ? 10 : 8;
}
static inline unsigned int pjx110_round_group(unsigned int idx)
{
    return idx>=8;
}
static inline unsigned int pjx110_round_next(unsigned int idx,unsigned int group)
{
    return idx+1>=pjx110_round_end(group) ? pjx110_round_first(group) : idx+1;
}
static inline void pjx110_round_init(struct pjx110_round *r)
{
    memset(r,0,sizeof(*r));
    r->cursor[0]=5;
    r->cursor[1]=8;
}
/* Saturation prevents wraparound after long execution or repeated charges. */
static inline unsigned long long pjx110_charge(unsigned long long used,
                                                unsigned long long delta,
                                                unsigned long long quota)
{
    if (used>=quota || delta>=quota-used) return quota;
    return used+delta;
}
/* Diagnostic PCP epoch model: one budget per CPU, not one per
 * group scan. Observe both group sequences without wiping an open
 * budget. A revision protects the unlocked consume failure path
 * from discarding newer accounting or a newly observed round.
 * All operations require the caller's round lock. */
struct pjx110_pcp_budget {
    unsigned long long seen[2], used, revision;
    int due;
};
static inline void pjx110_pcp_init(struct pjx110_pcp_budget *b)
{
    memset(b,0,sizeof(*b));
    b->due=1;
}
static inline void pjx110_pcp_observe(struct pjx110_pcp_budget *b,
                                     unsigned int group,
                                     unsigned long long seq)
{
    if (group>=2 || b->seen[group]==seq) return;
    b->seen[group]=seq;
    b->revision++;
    if (!b->due) {
        b->due=1;
        b->used=0;
    }
}
static inline void pjx110_pcp_skip(struct pjx110_pcp_budget *b,
                                  unsigned long long revision)
{
    if (b->due && b->revision==revision) {
        b->due=0;
        b->used=0;
        b->revision++;
    }
}
static inline int pjx110_pcp_account(struct pjx110_pcp_budget *b,
                                    unsigned long long delta)
{
    if (!b->due || !delta) return 0;
    b->revision++;
    b->used=pjx110_charge(b->used,delta,PJX110_PCP_QUOTA_NS);
    if (b->used<PJX110_PCP_QUOTA_NS) return 0;
    b->due=0;
    b->used=0;
    return 1;
}

/* Serialize the pure state with a caller-owned lock.
 * Each full budget advances the cursor only if this queue is current.
 * Other queue charges are retained until their turn. */
static inline void pjx110_round_advance(struct pjx110_round *r,unsigned int group)
{
    unsigned int idx=r->cursor[group];
    r->used[idx]=0;
    r->cursor[group]=pjx110_round_next(idx,group);
    if (r->cursor[group]==pjx110_round_first(group))
        r->sequence[group]++;
}
static inline int pjx110_round_account(struct pjx110_round *r,int idx,
                                       unsigned long long delta)
{
    unsigned int g;
    int exhausted;
    if (idx<5 || idx>=10 || !delta) return 0;
    g=pjx110_round_group(idx);
    r->used[idx]=pjx110_charge(r->used[idx],delta,pjx110_quota_ns[idx]);
    exhausted=r->used[idx]>=pjx110_quota_ns[idx];
    /* Bounded: at most the three queues in one cluster. */
    while (r->used[r->cursor[g]]>=pjx110_quota_ns[r->cursor[g]])
        pjx110_round_advance(r,g);
    return exhausted;
}

static inline int pjx110_group_index(const char *name)
{
    if (!name) return PJX110_DEFAULT_IDX;
    if (!strcmp(name,"display") || !strcmp(name,"multimedia")) return 5;
    if (!strcmp(name,"top-app") || !strcmp(name,"ss-top")) return 6;
    if (!strcmp(name,"ssfg") || !strcmp(name,"foreground")) return 7;
    if (!strcmp(name,"bg") || !strcmp(name,"log") ||
        !strcmp(name,"dex2oat") || !strcmp(name,"background")) return 9;
    return PJX110_DEFAULT_IDX;
}

/* Directly observed priority/attribute precedence in find_idx_from_task.
 * Pinned return values are logical indices; PCP hardware IDs start at 13.
 */
static inline int pjx110_task_index(int prio, unsigned long prop,
                                   unsigned long top, int group,
                                   int pinned, int cpu)
{
    unsigned int dl=prop & 0xff;
    if (pinned) return cpu>=0 && cpu<32 ? PJX110_GLOBAL_COUNT+cpu : -1;
    if (prio<=49 && dl<3) return 0;
    if ((top & 0xff) && !(top & (1UL<<17))) return 1;
    if (dl) return dl<PJX110_GLOBAL_COUNT ? (int)dl : PJX110_DEFAULT_IDX;
    if (prio<100) return 3;
    return group>=0 && group<PJX110_GLOBAL_COUNT ? group : PJX110_DEFAULT_IDX;
}
static inline int pjx110_misfit_index(unsigned int idx)
{
    return (idx>=1 && idx<=3) || (idx>=5 && idx<=7);
}
#endif
