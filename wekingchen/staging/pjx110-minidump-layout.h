/* SPDX-License-Identifier: GPL-2.0-only */
/* PJX110 stock BTF format, staging only. No buffer export or runtime policy. */
#ifndef PJX110_MINIDUMP_LAYOUT_H
#define PJX110_MINIDUMP_LAYOUT_H
#ifdef __KERNEL__
#include <linux/types.h>
#include <linux/stddef.h>
#include <linux/build_bug.h>
#else
#include <stddef.h>
typedef unsigned long long u64;
#define static_assert _Static_assert
#endif
#define PJX110_MD_SWITCHS 5
#define PJX110_MD_EXCEPS 5
#define PJX110_MD_EXCEP_IDS 27
#define PJX110_MD_GLOBAL_DSQS 10
#define PJX110_MD_CPU_SLOTS 32
struct meta_desc_t {
    char desc_str[32];
    u64 len, parse[3];
};
struct hmbird_switch_t {
    u64 switch_at, is_success, end_state, switch_reason;
};
struct snap_misc_t {
    u64 scx_enabled, curr_ss, scx_ops_enable_state_var, non_ext_task;
    u64 parctrl_high_ratio, parctrl_low_ratio, parctrl_high_ratio_l, parctrl_low_ratio_l;
    u64 isoctrl_high_ratio, isoctrl_low_ratio, misfit_ds, partial_enable;
    u64 iso_free_rescue, isolate_ctrl, snap_jiffies, snap_time;
};
struct panic_snapshot_t {
    struct meta_desc_t runnable_at_meta;
    u64 runnable_at[PJX110_MD_GLOBAL_DSQS];
    struct meta_desc_t rq_nr_meta;
    u64 rq_nr[PJX110_MD_CPU_SLOTS];
    struct meta_desc_t scxrq_nr_meta;
    u64 scxrq_nr[PJX110_MD_CPU_SLOTS];
    struct meta_desc_t snap_misc_meta;
    struct snap_misc_t snap_misc;
};
struct kernel_info_t {
    struct meta_desc_t sw_rec_meta;
    struct hmbird_switch_t sw_rec[PJX110_MD_SWITCHS];
    struct meta_desc_t sw_idx_meta;
    u64 sw_idx;
    struct meta_desc_t excep_rec_meta;
    u64 excep_rec[PJX110_MD_EXCEP_IDS][PJX110_MD_EXCEPS];
    struct meta_desc_t excep_idx_meta;
    u64 excep_idx[PJX110_MD_EXCEP_IDS];
    struct panic_snapshot_t snap;
};
struct md_meta_t {
    u64 version, self_len, unit_size, desc_meta_len, desc_str_len, switchs;
    u64 exceps, global_dsqs, parse_dimens, nr_cpus, real_cpus, nr_meta_desc, dump_real_size;
};
struct ko_info_t {};
struct md_info_t {
    struct md_meta_t meta;
    struct kernel_info_t kern_dump;
    struct ko_info_t ko_dump;
};
#define PJX_MD_SIZE(type, expected) static_assert(sizeof(struct type) == (expected), #type " size")
#define PJX_MD_OFF(type, field, expected) static_assert(offsetof(struct type, field) == (expected), #type "." #field " offset")
PJX_MD_SIZE(meta_desc_t, 64);
PJX_MD_SIZE(hmbird_switch_t, 32);
PJX_MD_SIZE(snap_misc_t, 128);
PJX_MD_SIZE(panic_snapshot_t, 976);
PJX_MD_SIZE(kernel_info_t, 2696);
PJX_MD_SIZE(md_meta_t, 104);
PJX_MD_SIZE(ko_info_t, 0);
PJX_MD_SIZE(md_info_t, 2800);
PJX_MD_OFF(md_meta_t, version, 0);
PJX_MD_OFF(md_meta_t, dump_real_size, 96);
PJX_MD_OFF(md_info_t, kern_dump, 104);
PJX_MD_OFF(md_info_t, ko_dump, 2800);
PJX_MD_OFF(kernel_info_t, sw_rec, 64);
PJX_MD_OFF(kernel_info_t, sw_idx, 288);
PJX_MD_OFF(kernel_info_t, excep_rec, 360);
PJX_MD_OFF(kernel_info_t, excep_idx, 1504);
PJX_MD_OFF(kernel_info_t, snap, 1720);
PJX_MD_OFF(panic_snapshot_t, runnable_at, 64);
PJX_MD_OFF(panic_snapshot_t, rq_nr, 208);
PJX_MD_OFF(panic_snapshot_t, scxrq_nr, 528);
PJX_MD_OFF(panic_snapshot_t, snap_misc, 848);
PJX_MD_OFF(snap_misc_t, snap_time, 120);
#undef PJX_MD_SIZE
#undef PJX_MD_OFF
#ifndef __KERNEL__
#undef static_assert
#endif
#endif
