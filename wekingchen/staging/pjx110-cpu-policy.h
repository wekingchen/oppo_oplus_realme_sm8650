/* SPDX-License-Identifier: GPL-2.0-only */
/* Staging only: pure one-word mask policy for the observed 32-CPU ABI.
 * No stock mask contents inferred from the device's possible CPU list.
 * The kernel integration must obtain the verified policy inputs first.
 */
#ifndef PJX110_CPU_POLICY_H
#define PJX110_CPU_POLICY_H
enum pjx110_cpu_class {
    PJX110_LITTLE = 0, PJX110_BIG = 1, PJX110_PARTIAL = 2,
    PJX110_EXCLUSIVE = 3, PJX110_EX_FREE = 4, PJX110_INVALID = 5,
};
struct pjx110_mask_policy {
    unsigned long ex_free, exclusive, partial, big, little;
};

/* Require a complete, disjoint partition of the possible CPUs.
 * An empty individual class is valid; an empty or out-of-range topology is not.
 */
static inline int pjx110_masks_valid(const struct pjx110_mask_policy *p,
                                     unsigned long possible)
{
    unsigned long seen = 0;
    unsigned long mask[5] = {p->ex_free,p->exclusive,p->partial,p->big,p->little};
    unsigned int i;
    if (!possible || (possible & ~0xffffffffUL))
        return 0;
    for (i=0;i<5;i++) {
        if ((mask[i] & ~possible) || (mask[i] & seen))
            return 0;
        seen |= mask[i];
    }
    return seen == possible;
}

/* The vendor's runtime exclusive override has priority over static class.
 * Caller must supply a coherent, validated policy snapshot.
 * Use possible rather than online for topology; offline CPUs cannot dispatch.
 */
static inline enum pjx110_cpu_class
pjx110_cpu_classify(const struct pjx110_mask_policy *p,
                    unsigned long possible, unsigned long online,
                    unsigned int cpu, int exclusive_override)
{
    unsigned long bit;
    if (cpu >= 32)
        return PJX110_INVALID;
    bit = 1UL << cpu;
    if (!(possible & online & bit) || !pjx110_masks_valid(p,possible))
        return PJX110_INVALID;
    if (exclusive_override)
        return PJX110_EXCLUSIVE;
    if (p->little & bit) return PJX110_LITTLE;
    if (p->big & bit) return PJX110_BIG;
    if (p->partial & bit) return PJX110_PARTIAL;
    if (p->exclusive & bit) return PJX110_EXCLUSIVE;
    if (p->ex_free & bit) return PJX110_EX_FREE;
    return PJX110_INVALID;
}
#endif
