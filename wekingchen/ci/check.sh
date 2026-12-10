#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
git fetch --no-tags origin main
git fetch --no-tags https://github.com/cctv18/oppo_oplus_realme_sm8650.git main
test "$(git rev-parse origin/main)" = "$(git rev-parse FETCH_HEAD)"
python3 wekingchen/check-isolation.py origin/main HEAD
while IFS= read -r -d '' f; do bash -n "$f"; done < <(find wekingchen -name '*.sh' -print0)
python3 -m compileall -q wekingchen
python3 -m unittest discover -s wekingchen -p 'test_*.py'
# Check the exact pinned source before apt or the large compiler archive.
common="$(sed -nE 's/^COMMON=([0-9a-f]{40})$/\1/p' wekingchen/build.sh)"
[[ "$common" =~ ^[0-9a-f]{40}$ ]]
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
for rel in include/linux/cgroup-defs.h include/linux/cgroup_subsys.h kernel/cgroup/cgroup-internal.h kernel/cgroup/cgroup.c kernel/cgroup/cgroup-v1.c kernel/cgroup/pids.c include/trace/hooks/sched.h kernel/sched/vendor_hooks.c kernel/time/tick-sched.c kernel/sched/ext.c kernel/sched/ext.h kernel/sched/debug.c kernel/sched/fair.c kernel/sched/pelt.h kernel/sched/sched.h kernel/sched/core.c kernel/fork.c include/linux/sched.h include/linux/sched/ext.h block/blk-mq.c; do
  mkdir -p "$tmp/$(dirname "$rel")"
  curl --fail --location --silent --show-error --retry 2 --connect-timeout 15 --max-time 90 \
    "https://raw.githubusercontent.com/OnePlusOSS/android_kernel_common_oneplus_sm8635/$common/$rel" -o "$tmp/$rel"
done
(cd "$tmp" && python3 "$ROOT/wekingchen/patches/prepare-157.py")
python3 wekingchen/patches/restore-idle-tick-hook.py "$tmp"
python3 wekingchen/patches/restore-scx-task-hooks.py "$tmp"
python3 wekingchen/patches/restore-scx-state.py "$tmp"
python3 wekingchen/patches/restore-scx-load-proc.py "$tmp"
python3 wekingchen/patches/restore-scx-layout.py "$tmp"
python3 wekingchen/patches/restore-scx-property.py "$tmp"
python3 wekingchen/patches/restore-scx-preempt.py "$tmp"
python3 wekingchen/patches/restore-scx-dsq-accounting.py "$tmp"
python3 wekingchen/patches/restore-pjx110-native-batch.py "$tmp"
python3 wekingchen/patches/restore-scx-rq-init.py "$tmp"
python3 wekingchen/patches/restore-pjx110-native-control.py "$tmp"
python3 wekingchen/patches/restore-pjx110-walt.py "$tmp"
python3 wekingchen/patches/restore-pjx110-quota.py "$tmp"
python3 wekingchen/patches/restore-pjx110-idle-policy.py "$tmp"
python3 wekingchen/patches/restore-pjx110-provider-exit.py "$tmp"
python3 wekingchen/patches/restore-pjx110-task-lifetime.py "$tmp"
python3 wekingchen/patches/restore-pjx110-cfs-bandwidth.py "$tmp"
python3 wekingchen/patches/restore-pjx110-pids.py "$tmp"
# Check the real fork caller and error-unwind labels, not only patch fixtures.
python3 - "$tmp" <<'PY'
import sys
from pathlib import Path
root = Path(sys.argv[1])
fork = (root / "kernel/fork.c").read_text()
core = (root / "kernel/sched/core.c").read_text()
ext = (root / "kernel/sched/ext.c").read_text()

def ordered(source, name, *anchors):
    pos = -1
    for anchor in anchors:
        if source.count(anchor) != 1:
            raise SystemExit(f"{name}: missing or ambiguous anchor {anchor!r}")
        next_pos = source.index(anchor)
        if next_pos <= pos:
            raise SystemExit(f"{name}: unexpected order of {anchor!r}")
        pos = next_pos

ordered(core, "scheduler allocation / cancellation",
        "ret = scx_pre_fork(p);\n\tif (ret)\n\t\treturn ret;",
        "goto out_cancel;",
        "out_cancel:\n\tscx_cancel_fork(p);\n\treturn ret;")
ordered(fork, "copy_process ownership / unwind",
        "retval = sched_fork(clone_flags, p);\n\tif (retval)\n\t\tgoto bad_fork_cleanup_policy;",
        "retval = perf_event_init_task(p, clone_flags);\n\tif (retval)\n\t\tgoto bad_fork_sched_cancel_fork;",
        "retval = sched_cgroup_fork(p, args);\n\tif (retval)\n\t\tgoto bad_fork_cancel_cgroup;",
        "sched_post_fork(p);",
        "bad_fork_cancel_cgroup:\n\tcgroup_cancel_fork(p, args);",
        "bad_fork_sched_cancel_fork:\n\tsched_cancel_fork(p);",
        "bad_fork_cleanup_policy:",
        "bad_fork_free:",
        "delayed_free_task(p);")
ordered(fork, "normal final release",
        "void __put_task_struct(struct task_struct *tsk)",
        "sched_ext_free(tsk);",
        "sched_core_free(tsk);\n\tfree_task(tsk);")
ordered(fork, "SCX object release after vendor callback",
        "void free_task(struct task_struct *tsk)",
        "trace_android_vh_free_task(tsk);",
        "kfree(tsk->scx);\n\ttsk->scx = NULL;",
        "bpf_task_storage_free(tsk);\n\tfree_task_struct(tsk);")
ordered(ext, "SCX allocation and publication",
        "int scx_pre_fork(struct task_struct *p)",
        "if (!p->scx)\n\t\treturn -ENOMEM;",
        "INIT_LIST_HEAD(&p->scx->tasks_node);",
        "percpu_down_read(&scx_fork_rwsem);",
        "void scx_post_fork(struct task_struct *p)",
        "list_add_tail(&p->scx->tasks_node, &scx_tasks);")
print("Pinned-source fork ownership/unwind contracts passed")
PY
echo "Quick checks and pinned-source SCX lifetime / CFS / PID storage preflight passed"
