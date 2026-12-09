/* SPDX-License-Identifier: GPL-2.0-only */
/* Batch staging: validated input contract for the remaining vendor callbacks.
 * This is not a stock scheduler or a replacement for the real locked DSQs.
 * Do not wire it until the caller supplies verified mask values and real
 * callback registration / task lifetime / rq lock guarantees.
 */
#ifndef PJX110_VENDOR_POLICY_H
#define PJX110_VENDOR_POLICY_H
#include "pjx110-cpu-policy.h"

enum pjx110_vendor_queue {
    PJX110_PERIOD = 0, PJX110_NON_PERIOD = 1,
    PJX110_LOCAL_PCP = 2,
};
struct pjx110_vendor_ops {
    void (*get_util)(int cpu, const void *task, unsigned long long *util);
    void (*cpu_exclusive)(int cpu, int *exclusive);
    void (*consume_allowed)(void *rq, void *rf, int type, int *allowed);
};
struct pjx110_vendor_snapshot {
    enum pjx110_cpu_class cpu_class;
    unsigned long long cpu_util;
    int period_allowed, nonperiod_allowed;
};

/* No hardcoded donor masks: keep the last verified snapshot on failure. */
static inline int
pjx110_init_masks(struct pjx110_mask_policy *out,
                  const struct pjx110_mask_policy *verified,
                  unsigned long possible)
{
    if (!out || !verified || !pjx110_masks_valid(verified, possible))
        return 0;
    *out = *verified;
    return 1;
}

/* The stock get_util callback accepts (cpu,NULL) or (-1,task).
 * A provider must actually supply the value; zero is a valid result.
 * 'ready' means the real callback is registered and safe to call, not merely
 * a vendor readiness flag. The adapter owns the task reference.
 */
static inline int
pjx110_read_util(const struct pjx110_vendor_ops *ops, int ready,
                int cpu, const void *task, unsigned long possible,
                unsigned long online, unsigned long long *out)
{
    unsigned long long value = ~0ULL;
    if (!ops || !ready || !ops->get_util || !out)
        return 0;
    if (task) {
        if (cpu != -1)
            return 0;
    } else if (cpu < 0 || cpu >= 32 ||
               !((possible & online) & (1UL << cpu))) {
        return 0;
    }
    ops->get_util(cpu, task, &value);
    if (value == ~0ULL)
        return 0;
    *out = value;
    return 1;
}

/* The real consume hook is a veto: initialize each permission to one.
 * The queue kind is NOT the stock GLOBAL_DSQ/PCP_DSQ storage enum.
 * Require a real rq and rq_flags, and use one coherent mask snapshot.
 */
static inline int
pjx110_sample_vendor(const struct pjx110_vendor_ops *ops, int ready,
                      const struct pjx110_mask_policy *masks,
                      unsigned long possible, unsigned long online,
                      unsigned int cpu, void *rq, void *rf,
                      struct pjx110_vendor_snapshot *out)
{
    struct pjx110_vendor_snapshot s;
    int exclusive = -1;
    if (!ops || !ready || !ops->cpu_exclusive || !ops->consume_allowed ||
        !masks || !rq || !rf || !out || cpu >= 32 ||
        !((possible & online) & (1UL << cpu)) ||
        !pjx110_masks_valid(masks, possible))
        return 0;
    ops->cpu_exclusive((int)cpu, &exclusive);
    if (exclusive != 0 && exclusive != 1)
        return 0;
    s.cpu_class = pjx110_cpu_classify(masks, possible, online, cpu, exclusive);
    if (s.cpu_class == PJX110_INVALID ||
        !pjx110_read_util(ops, ready, (int)cpu, 0, possible, online, &s.cpu_util))
        return 0;
    s.period_allowed = 1;
    s.nonperiod_allowed = 1;
    ops->consume_allowed(rq, rf, PJX110_PERIOD, &s.period_allowed);
    ops->consume_allowed(rq, rf, PJX110_NON_PERIOD, &s.nonperiod_allowed);
    if ((s.period_allowed != 0 && s.period_allowed != 1) ||
        (s.nonperiod_allowed != 0 && s.nonperiod_allowed != 1))
        return 0;
    *out = s;
    return 1;
}

/* Permission layer only, not a scheduling algorithm. The real dispatch
 * implementation must still honor affinity, migration, queue locks,
 * rescue/partial policy and starvation prevention. Never reinterpret a
 * general SLIM queue as period/nonperiod.
 */
static inline int
pjx110_vendor_permits(const struct pjx110_vendor_snapshot *s,
                      enum pjx110_vendor_queue queue,
                      int pcp_eligible)
{
    if (!s || s->cpu_class < PJX110_LITTLE ||
        s->cpu_class >= PJX110_INVALID)
        return 0;
    switch (queue) {
    case PJX110_PERIOD: return s->period_allowed == 1;
    case PJX110_NON_PERIOD: return s->nonperiod_allowed == 1;
    case PJX110_LOCAL_PCP: return pcp_eligible == 1;
    default: return 0;
    }
}
#endif
