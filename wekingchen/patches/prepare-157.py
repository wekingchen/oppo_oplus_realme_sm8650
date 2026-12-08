#!/usr/bin/env python3
"""Exact-match source transformations for PR #85 and SYSVIPC slots 6/7/8.
Run only in a disposable kernel source directory.
"""
from pathlib import Path
def replace(path, old, new):
    p = Path(path)
    s = p.read_text()
    if s.count(old) != 1:
        raise SystemExit(f"{path}: expected exactly one match: {old!r}")
    p.write_text(s.replace(old, new, 1))

replace("block/blk-mq.c", "EXPORT_SYMBOL_GPL(test_task_ux);\n", "")
replace("include/linux/sched.h", """\tANDROID_KABI_USE(1, unsigned int saved_state);
#ifdef CONFIG_SLIM_SCHED
\tANDROID_KABI_USE(2, unsigned long sched_prop);
\tANDROID_KABI_USE(3, struct sched_ext_entity *scx);
\tANDROID_KABI_USE(4, struct task_dma_buf_info *dmabuf_info);
#else
\tANDROID_KABI_USE(2, struct task_dma_buf_info *dmabuf_info);
\tANDROID_KABI_RESERVE(3);
\tANDROID_KABI_RESERVE(4);
#endif""", """\tANDROID_KABI_USE(1, unsigned int saved_state);
\tANDROID_KABI_USE(2, struct task_dma_buf_info *dmabuf_info);
#ifdef CONFIG_SLIM_SCHED
\tANDROID_KABI_USE(3, unsigned long sched_prop);
\tANDROID_KABI_USE(4, struct sched_ext_entity *scx);
#else
\tANDROID_KABI_RESERVE(3);
\tANDROID_KABI_RESERVE(4);
#endif""")
replace("include/linux/sched.h", """#ifdef CONFIG_SYSVIPC
\tstruct sysv_sem\t\t\tsysvsem;
\tstruct sysv_shm\t\t\tsysvshm;
#endif""", "")
replace("include/linux/sched.h", """\tANDROID_KABI_RESERVE(6);
\tANDROID_KABI_RESERVE(7);
\tANDROID_KABI_RESERVE(8);""", """#ifdef CONFIG_SYSVIPC
\tANDROID_KABI_USE(6, struct sysv_sem sysvsem);
\t_ANDROID_KABI_REPLACE(ANDROID_KABI_RESERVE(7); ANDROID_KABI_RESERVE(8), struct sysv_shm sysvshm);
#else
\tANDROID_KABI_RESERVE(6);
\tANDROID_KABI_RESERVE(7);
\tANDROID_KABI_RESERVE(8);
#endif""")
