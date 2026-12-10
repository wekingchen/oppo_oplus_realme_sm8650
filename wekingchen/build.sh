#!/usr/bin/env bash
set -Eeuo pipefail
trap 'echo "Build failed at line $LINENO" >&2' ERR
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
REPORT="$ROOT/ace3pro-diagnostic"
mkdir -p "$REPORT"
trap 'rm -rf "$WORK"' EXIT
COMMON=b751c2e84e8d66d0b192a5f58855846d0abf4ec4
VENDOR=a6154599c44fbb1e7fa12f423b814646441bd3d8
UPSTREAM=63a88230dfd66052ba100e8fa09e53a8e70e3288
LINKS=1c9edfd50d2a65af215f3caa00eff16df86f93a2
fetch() { curl --fail --location --retry 3 --silent --show-error "$1" -o "$2"; }
cd "$WORK"
fetch "https://github.com/OnePlusOSS/android_kernel_common_oneplus_sm8635/archive/$COMMON.tar.gz" common.tar.gz
mkdir common
tar -xzf common.tar.gz --strip-components=1 -C common
rm common.tar.gz
bash "$ROOT/wekingchen/ci/fetch-toolchain.sh"
tool_cache="${ACE3PRO_TOOLCHAIN_CACHE:-$HOME/.cache/ace3pro/toolchain}"
unzip -q "$tool_cache/clang-r547379.zip" -d clang20
unzip -q "$tool_cache/build-tools.zip" -d build-tools
export PATH="$WORK/clang20/bin:$WORK/build-tools/bin:$PATH"
clang --version
cd common
[[ "$(make -s kernelversion)" == 6.1.157 ]]
# PR #85: exact KABI and duplicate-export fix + rebased SYSVIPC patch.
python3 "$ROOT/wekingchen/patches/prepare-157.py"
# Restore the actual vendor hook; not a stub, and never override its CRC.
python3 "$ROOT/wekingchen/patches/restore-idle-tick-hook.py" "$PWD"
python3 "$ROOT/wekingchen/patches/restore-scx-task-hooks.py" "$PWD"
python3 "$ROOT/wekingchen/patches/restore-scx-state.py" "$PWD"
python3 "$ROOT/wekingchen/patches/restore-scx-load-proc.py" "$PWD"
python3 "$ROOT/wekingchen/patches/restore-scx-layout.py" "$PWD"
python3 "$ROOT/wekingchen/patches/restore-scx-property.py" "$PWD"
python3 "$ROOT/wekingchen/patches/restore-scx-preempt.py" "$PWD"
python3 "$ROOT/wekingchen/patches/restore-scx-dsq-accounting.py" "$PWD"
python3 "$ROOT/wekingchen/patches/restore-pjx110-native-batch.py" "$PWD"
python3 "$ROOT/wekingchen/patches/restore-scx-rq-init.py" "$PWD"
python3 "$ROOT/wekingchen/patches/restore-pjx110-native-control.py" "$PWD"
python3 "$ROOT/wekingchen/patches/restore-pjx110-walt.py" "$PWD"
python3 "$ROOT/wekingchen/patches/restore-pjx110-quota.py" "$PWD"
python3 "$ROOT/wekingchen/patches/restore-pjx110-idle-policy.py" "$PWD"
python3 "$ROOT/wekingchen/patches/restore-pjx110-provider-exit.py" "$PWD"
python3 "$ROOT/wekingchen/patches/restore-pjx110-task-lifetime.py" "$PWD"
# Fill dangling vendor symlinks as in PR #85; discard only the symlink deletion hunks.
rm -rf drivers/soc/oplus/oplus_resctrl drivers/soc/oplus/storage kernel/locking/locking_main.h kernel/locking/oplus_locking.c kernel/locking/sa_common_struct.h kernel/oplus_cpu
fetch "https://github.com/cctv18/android_kernel_common_oneplus_sm8650/commit/$LINKS.patch" "$WORK/links.patch"
python3 - "$WORK/links.patch" <<'PY'
import re, sys
from pathlib import Path
p = Path(sys.argv[1])
s, n = re.subn(r"diff --git a/[^\n]+\ndeleted file mode 120000\n.*?(?=\ndiff --git |\Z)", "", p.read_text(), flags=re.S)
if not n:
    raise SystemExit("expected deleted symlink hunks")
p.write_text(s)
PY
git apply --check "$WORK/links.patch"
git apply "$WORK/links.patch"
for rel in sched/sched_assist/sa_common.c sched/sched_assist/sa_common.h sched/sched_assist/sa_ddl.c sched/sched_assist/sa_fair.c sched/sched_assist/sa_oemdata.c sched/sched_assist/sched_assist.c waker_identify/waker_identify.c; do
  test -f "kernel/oplus_cpu/$rel"
  fetch "https://raw.githubusercontent.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8635/$VENDOR/vendor/oplus/kernel/cpu/$rel" "kernel/oplus_cpu/$rel"
done
# Reuse pinned upstream patches, never silently ignore a failed hunk.
for p in fix_oplus_bsp_midas.patch ntsync_base.patch ntsync_compat_android14-6.1.patch; do
  git -C "$ROOT" show "$UPSTREAM:droidspaces_patch/$p" > "$WORK/$p"
  patch --batch --forward --fuzz=0 -p1 --dry-run < "$WORK/$p"
  patch --batch --forward --fuzz=0 -p1 < "$WORK/$p"
done
python3 "$ROOT/wekingchen/patches/restore-pjx110-cfs-bandwidth.py" "$PWD"
python3 "$ROOT/wekingchen/patches/restore-pjx110-pids.py" "$PWD" --inventory "$REPORT/pids-external-inventory.json"
cfg=arch/arm64/configs/gki_defconfig
# Archive build has no SCM suffix; preserve the observed stock release identity.
scripts/config --file "$cfg" --set-str LOCALVERSION "-android14-11-o-g00d81d97d759"
scripts/config --file "$cfg" --disable LOCALVERSION_AUTO
# Preserve the verified stock public module-signing trust anchor; no signing bypass.
python3 "$ROOT/wekingchen/tools/audit_module_trust.py" --prepare "$PWD"
scripts/config --file "$cfg" --set-str SYSTEM_TRUSTED_KEYS "certs/pjx110-stock-module.pem"
required=(SYSVIPC POSIX_MQUEUE NAMESPACES PID_NS IPC_NS UTS_NS USER_NS DEVTMPFS NET_NS VETH BRIDGE NETFILTER_XT_MATCH_ADDRTYPE NTSYNC MODVERSIONS PROC_FS)
# Targeted follow-up to the device-tested Run26, with exact config delta auditing.
required+=(MACVLAN IP6_NF_NAT IP6_NF_TARGET_MASQUERADE CFS_BANDWIDTH CGROUP_PIDS)
for option in "${required[@]}"; do
  scripts/config --file "$cfg" --enable "$option"
done
# CFS and PID private storage experiment; preserve original controller IDs.
# Module trust, existing CRC and layout gates remain unchanged.
# Unique /proc/version identity for later RAM-boot verification, without changing UTS_RELEASE.
commit="$(git -C "$ROOT" rev-parse HEAD)"
if [[ "${GITHUB_RUN_ID:-}" =~ ^[0-9]+$ && "${GITHUB_RUN_ATTEMPT:-}" =~ ^[0-9]+$ ]]; then
  build_id="${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"
else
  build_id="local-$(python3 -c 'import secrets; print(secrets.token_hex(6))')"
fi
export KBUILD_BUILD_USER=ace3pro
export KBUILD_BUILD_HOST="ace3pro-${commit:0:12}-$build_id"
make_args=(LLVM=1 ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- O=out)
make "${make_args[@]}" gki_defconfig
for option in "${required[@]}"; do
  grep -qx "CONFIG_$option=y" out/.config || { echo "Missing CONFIG_$option=y"; exit 1; }
done
cp out/.config "$REPORT/kernel.config"
python3 "$ROOT/wekingchen/audit_config_drift.py" "$REPORT" --droidspaces-full
make -j"$(nproc)" "${make_args[@]}" Image
symvers=out/vmlinux.symvers
if [[ ! -s "$symvers" ]]; then symvers=out/Module.symvers; fi
test -s "$symvers"
if awk '$2 == "test_task_ux" { found=1 } END { exit !found }' "$symvers"; then
  echo "Conflict: test_task_ux is still exported"; exit 1
fi
cp "$symvers" "$REPORT/vmlinux.symvers"
cp out/arch/arm64/boot/Image "$REPORT/"
make -s "${make_args[@]}" kernelrelease > "$REPORT/kernelrelease.txt"
test "$(cat "$REPORT/kernelrelease.txt")" = "6.1.157-android14-11-o-g00d81d97d759"
python3 "$ROOT/wekingchen/tools/temporary_boot_identity.py" manifest \
  "$REPORT/Image" "$KBUILD_BUILD_HOST" "$REPORT/temporary-boot-identity.json" \
  --compile-header out/include/generated/compile.h \
  --version-header out/include/generated/utsversion.h \
  --system-map out/System.map
python3 "$ROOT/wekingchen/audit_abi.py" "$REPORT"
regression_status=0
python3 "$ROOT/wekingchen/audit_regression.py" "$REPORT" --droidspaces-full || regression_status=$?
layout_status=0
python3 "$ROOT/wekingchen/audit_layout.py" "$REPORT" || layout_status=$?
trust_status=0
python3 "$ROOT/wekingchen/tools/audit_module_trust.py" --report "$REPORT" || trust_status=$?
printf '%s\n' "common=$COMMON" "vendor=$VENDOR" "upstream=$UPSTREAM" "links=$LINKS" "repository_commit=$(git -C "$ROOT" rev-parse HEAD)" "root=none" "status=diagnostic-not-validated" > "$REPORT/provenance.txt"
(cd "$REPORT" && sha256sum Image vmlinux.symvers kernel.config kernelrelease.txt abi-targeted.json abi-regression.json abi-layout.json module-trust.json config-drift.json temporary-boot-identity.json pids-external-inventory.json > SHA256SUMS)
if (( regression_status || layout_status || trust_status )); then exit 1; fi
