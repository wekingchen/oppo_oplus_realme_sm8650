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
for rel in include/trace/hooks/sched.h kernel/sched/vendor_hooks.c kernel/time/tick-sched.c kernel/sched/ext.c kernel/sched/ext.h kernel/sched/debug.c kernel/sched/sched.h kernel/sched/core.c kernel/fork.c include/linux/sched.h include/linux/sched/ext.h block/blk-mq.c; do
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
echo "Quick checks and pinned-source SCX lifetime preflight passed"
