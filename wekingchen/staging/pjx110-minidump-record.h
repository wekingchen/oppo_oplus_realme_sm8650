/* SPDX-License-Identifier: GPL-2.0-only */
/* Staging only. Metadata format version must come from stock evidence.
 * Caller owns serialization, verified metadata and real scheduler samples.
 * No live panic notifier or export is installed by this header.
 */
#ifndef PJX110_MINIDUMP_RECORD_H
#define PJX110_MINIDUMP_RECORD_H
#include "pjx110-minidump-layout.h"
#ifdef __KERNEL__
#include <linux/string.h>
#else
#include <string.h>
#endif

static inline void pjx110_md_desc(struct meta_desc_t *d, const char *name,
                                  u64 a, u64 b, u64 c)
{
    size_t n = strlen(name);
    memset(d, 0, sizeof(*d));
    if (n >= sizeof(d->desc_str))
        n = sizeof(d->desc_str) - 1;
    memcpy(d->desc_str, name, n);
    d->parse[0] = a;
    d->parse[1] = b;
    d->parse[2] = c;
    d->len = a * b * c;
}

/* Follows the donor metadata dimensions, but takes the version explicitly.
 * Stock metadata values still need independent confirmation before export.
 */
static inline int pjx110_md_init(struct md_info_t *m, int version_verified,
                                 u64 version, unsigned int possible_count,
                                 unsigned int nr_ids)
{
    struct kernel_info_t *k;
    if (!m || !version_verified || !possible_count ||
        possible_count > nr_ids || nr_ids > PJX110_MD_CPU_SLOTS)
        return 0;
    memset(m, 0, sizeof(*m));
    m->meta.version = version;
    m->meta.self_len = sizeof(m->meta) / sizeof(u64);
    m->meta.unit_size = sizeof(u64);
    m->meta.desc_meta_len = sizeof(struct meta_desc_t) / sizeof(u64);
    m->meta.desc_str_len = sizeof(k->sw_rec_meta.desc_str) / sizeof(u64);
    m->meta.switchs = PJX110_MD_SWITCHS;
    m->meta.exceps = PJX110_MD_EXCEPS;
    m->meta.global_dsqs = PJX110_MD_GLOBAL_DSQS;
    m->meta.parse_dimens = 3;
    m->meta.nr_cpus = possible_count;
    m->meta.real_cpus = nr_ids;
    m->meta.nr_meta_desc = 8;
    m->meta.dump_real_size = sizeof(*m) / sizeof(u64);
    k = &m->kern_dump;
    pjx110_md_desc(&k->sw_rec_meta, "switch record :", 1, PJX110_MD_SWITCHS, 4);
    pjx110_md_desc(&k->sw_idx_meta, "switch idx :", 1, 1, 1);
    pjx110_md_desc(&k->excep_rec_meta, "excep record :", 1, PJX110_MD_EXCEP_IDS, PJX110_MD_EXCEPS);
    pjx110_md_desc(&k->excep_idx_meta, "excep idx :", 1, 1, PJX110_MD_EXCEP_IDS);
    pjx110_md_desc(&k->snap.runnable_at_meta, "each dsq runnable at :", 1, 1, PJX110_MD_GLOBAL_DSQS);
    pjx110_md_desc(&k->snap.rq_nr_meta, "rq runnable task nr:", 1, 1, possible_count);
    pjx110_md_desc(&k->snap.scxrq_nr_meta, "scxrq runnable task nr :", 1, 1, possible_count);
    pjx110_md_desc(&k->snap.snap_misc_meta, "misc snap params :", 1, 1, sizeof(struct snap_misc_t)/sizeof(u64));
    return 1;
}

static inline int pjx110_md_switch(struct md_info_t *m,
                                    const struct hmbird_switch_t *record)
{
    u64 i;
    if (!m || !record || m->kern_dump.sw_idx >= PJX110_MD_SWITCHS)
        return 0;
    i = m->kern_dump.sw_idx;
    m->kern_dump.sw_rec[i] = *record;
    m->kern_dump.sw_idx = (i + 1) % PJX110_MD_SWITCHS;
    return 1;
}

static inline int pjx110_md_exception(struct md_info_t *m, unsigned int id,
                                       u64 at)
{
    u64 i;
    if (!m || id >= PJX110_MD_EXCEP_IDS ||
        m->kern_dump.excep_idx[id] >= PJX110_MD_EXCEPS)
        return 0;
    i = m->kern_dump.excep_idx[id];
    m->kern_dump.excep_rec[id][i] = at;
    m->kern_dump.excep_idx[id] = (i + 1) % PJX110_MD_EXCEPS;
    return 1;
}

/* Samples are pre-collected by the scheduler under the appropriate locks.
 * Do not take an arbitrary DSQ lock or dereference a task during panic.
 * Refuse incomplete snapshots instead of manufacturing zero samples.
 */
static inline int
pjx110_md_snapshot(struct md_info_t *m,
                   const u64 *runnable_at, unsigned int queues,
                   const u64 *rq_nr, const u64 *scx_nr, unsigned int cpu_slots,
                   const struct snap_misc_t *misc)
{
    struct panic_snapshot_t *s;
    if (!m || !runnable_at || !rq_nr || !scx_nr || !misc ||
        queues != PJX110_MD_GLOBAL_DSQS || cpu_slots != PJX110_MD_CPU_SLOTS)
        return 0;
    s = &m->kern_dump.snap;
    memcpy(s->runnable_at, runnable_at, sizeof(s->runnable_at));
    memcpy(s->rq_nr, rq_nr, sizeof(s->rq_nr));
    memcpy(s->scxrq_nr, scx_nr, sizeof(s->scxrq_nr));
    s->snap_misc = *misc;
    return 1;
}
#endif
