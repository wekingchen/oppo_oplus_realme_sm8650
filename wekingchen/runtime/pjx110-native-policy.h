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
#define PJX110_MASK_EX_FREE 0x90UL
#define PJX110_MASK_EXCLUSIVE 0x00UL
#define PJX110_MASK_PARTIAL 0x60UL
#define PJX110_MASK_BIG 0x0cUL
#define PJX110_MASK_LITTLE 0x03UL

static const unsigned int pjx110_deadline_ms[PJX110_GLOBAL_COUNT] =
    {0, 1, 2, 4, 6, 8, 16, 32, 64, 128};
#define PJX110_PCP_DEADLINE_MS 20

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
