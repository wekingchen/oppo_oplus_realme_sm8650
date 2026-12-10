#!/system/bin/sh
# PJX110 Run31 controlled single-ZIP installer; local LKG proof required.
# SPDX-License-Identifier: GPL-2.0-only
properties() { '
kernel.string=Ace 3 Pro 1301 / Run31 SingleZIP v3 controlled installer
do.devicecheck=0
do.modules=0
do.systemless=0
do.cleanup=1
do.cleanuponabort=1
supported.versions=16
'; }

set -eu
export LC_ALL=C
umask 077
BLOCK=/dev/block/by-name/boot_a
OTA=PJX110_11.F.18_2180_202610152246
SIZE=201326592
RAW_SIZE=36174336
PATCHED_SIZE=36475488
STOCK_SIZE=36205152
STOCK_RAW_SIZE=35904000
STOCK_RAW_HASH=1cbf9160d7b8f4aee65f209249ac389e8b23c2884384c4150e41857b569ff681
META_SIZE=2496
META_HASH=87bfc36292750103a596bf8073b2d1f6a79872f80ad80cddfb059c0d577cd97c
STATE=/data/adb/pjx110-run31-singlezip-v2
RAW_HASH=a7aaacb39f6111884ea4183c6a3d9aebcc440c6093a7fc433037dedd6a2065e9
BANNER='Linux version 6.1.157-android14-11-o-g00d81d97d759 (ace3pro@ace3pro-4d02162818eb-48477676399-1)'
PKG=me.bmax.apatch
PKG_VERSION=11307
KP_VERSION=0xe00
PKGDIR=$(pwd)
RAW="$PKGDIR/run31-Image"
STOCK_REF="$PKGDIR/stock-reference-Image"
info() {
    printf '%s\n' "$*" >&2
    case "${OUTFD:-}" in
        ''|*[!0-9]*) ;;
        *) printf 'ui_print %s\n' "$*" >> "/proc/self/fd/$OUTFD" 2>/dev/null || : ;;
    esac
}
fail() { info "ERROR: $*"; exit 1; }
BOOTCONFIG=/proc/bootconfig
CMDLINE=/proc/cmdline
unlock_check() {
    raw=$(
        if [ -r "$BOOTCONFIG" ]; then
            awk -F= '$1 ~ /^[[:space:]]*androidboot\.(vbmeta\.device_state|flash\.locked|verifiedbootstate)[[:space:]]*$/ {
                k=$1; v=$2; gsub(/[[:space:]"]/, "", k); gsub(/[[:space:]"]/, "", v);
                print k "=" v
            }' "$BOOTCONFIG"
        fi
        if [ -r "$CMDLINE" ]; then
            tr ' ' '\n' < "$CMDLINE" | grep -E '^androidboot\.(vbmeta\.device_state|flash\.locked|verifiedbootstate)=' || :
        fi
    )
    props=$(printf '%s\n' \
        "androidboot.vbmeta.device_state=$(getprop ro.boot.vbmeta.device_state)" \
        "androidboot.flash.locked=$(getprop ro.boot.flash.locked)" \
        "androidboot.verifiedbootstate=$(getprop ro.boot.verifiedbootstate)")
    positive='^androidboot\.(vbmeta\.device_state=unlocked|flash\.locked=0|verifiedbootstate=orange)$'
    negative='^androidboot\.(vbmeta\.device_state=locked|flash\.locked=1|verifiedbootstate=(green|yellow|red))$'
    # Explicit negative raw evidence always blocks; do not bypass a locked device.
    if printf '%s\n' "$raw" | grep -Eq "$negative"; then
        fail 'Bootloader-provided state is locked or contradictory'
    fi
    if printf '%s\n' "$raw" | grep -Eq "$positive"; then
        info 'Bootloader unlock confirmed by kernel boot parameters'
        if printf '%s\n' "$props" | grep -Eq "$negative"; then
            info 'Android properties disagree with boot parameters; using bootloader-provided state'
        fi
        return 0
    fi
    if printf '%s\n' "$props" | grep -Eq "$negative"; then
        fail 'Android reports locked state and no positive bootloader parameter was found'
    fi
    if printf '%s\n' "$props" | grep -Eq "$positive"; then
        info 'Bootloader unlock confirmed by Android properties'
        return 0
    fi
    fail 'Unlock state unavailable: check bootconfig/cmdline and bootloader; no write performed'
}

hash() { sha256sum "$1" | awk '{print $1}'; }
bytes() { wc -c < "$1" | tr -d ' '; }
[ "$(id -u)" = 0 ] || fail 'Root required'
[ "$(getprop sys.boot_completed)" = 1 ] || fail 'Android boot mode required'
[ "$(getprop ro.product.model)" = PJX110 ] || fail 'Wrong device'
[ "$(getprop ro.build.version.ota)" = "$OTA" ] || fail 'Wrong OTA'
[ "$(getprop ro.boot.slot_suffix)" = _a ] || fail 'Expected verified A slot'
unlock_check
if grep -Fq "$BANNER" /proc/version; then
    MODE=verify
elif grep -Fq 'Linux version 6.1.157-android14-11-o-g00d81d97d759 (build-user@build-host)' /proc/version; then
    MODE=install
else
    fail 'Unsupported running kernel'
fi
[ -b "$BLOCK" ] || fail 'Missing boot_a'
[ "$(blockdev --getsize64 "$BLOCK")" = "$SIZE" ] || fail 'Unexpected boot partition size'
[ -f "$RAW" ] && [ ! -L "$RAW" ] || fail 'Missing bundled unpatched Run31 Image'
[ "$(bytes "$RAW")" = "$RAW_SIZE" ] && [ "$(hash "$RAW")" = "$RAW_HASH" ] || fail 'Bundled Image mismatch'
info 'Device and bundled original Run31 Image: PASS.'
# Use only the installed, expected APatch manager; no downloads and no
# application private data, SuperKey retrieval, app settings or root changes.
version=$(dumpsys package "$PKG" | awk '/^[[:space:]]*versionCode=/ {v=$1; sub(/^versionCode=/,"",v); if (!seen++) print v}')
[ "$version" = "$PKG_VERSION" ] || fail 'Expected installed APatch manager version 11307'
paths=$(pm path "$PKG")
[ "$(printf '%s\n' "$paths" | awk 'END {print NR}')" = 1 ] || fail 'Split or missing APatch APK is not supported'
case "$paths" in package:/data/app/*/base.apk) APK=${paths#package:} ;; *) fail 'Unexpected APatch APK location' ;; esac
[ -f "$APK" ] || fail 'APatch APK unavailable'
# Fixed root-only state directory; do not trust an existing symlink or permissions.
if [ ! -e "$STATE" ]; then
    mkdir -m 700 "$STATE" || fail 'Cannot create private state directory'
fi
[ -d "$STATE" ] && [ ! -L "$STATE" ] || fail 'Invalid state directory'
[ "$(stat -c '%u:%a' "$STATE")" = 0:700 ] || fail 'State must be root-owned mode 700'
LOCK="$STATE/lock"
mkdir -m 700 "$LOCK" || fail 'Another installer or unfinished recovery exists'
WORK=$(mktemp -d /data/local/tmp/pjx110-singlezip.XXXXXX) || { rmdir "$LOCK"; fail 'Private work directory creation failed'; }
writing=0
committed=0
cleanup() {
    rc=$?
    trap - 0 HUP INT TERM
    if [ "$writing" = 1 ] && [ "$committed" = 0 ]; then
        info 'Write or verification failed; restoring original boot_a.'
        if dd if="$WORK/boot-template.img" of="$BLOCK" bs=1048576 2>/dev/null &&
           sync && [ "$(hash "$BLOCK")" = "$BEFORE" ]; then
            info 'ROLLBACK PASS: original boot restored.'
        else
            info 'ROLLBACK FAILED: DO NOT REBOOT normally. Use original PC recovery backup.'
            info "Private recovery snapshot retained at $STATE/original-boot.img"
            exit 1
        fi
        rc=1
    fi
    cd /
    rm -rf "$WORK"
    rmdir "$LOCK"
    exit "$rc"
}
trap cleanup 0
trap 'exit 1' HUP INT TERM
cd "$WORK"
# All private bytes stay in a root-owned temporary directory, outside AKHOME.
unzip -p "$APK" lib/arm64-v8a/libkptools.so > kptools 2>/dev/null || fail 'Cannot extract installed APatch patch tool'
unzip -p "$APK" assets/kpimg > kpimg 2>/dev/null || fail 'Cannot extract installed APatch patch payload'
[ -s kptools ] && [ -s kpimg ] || fail 'Empty APatch component'
chmod 700 kptools
# Never forward raw kptools output; even informational listing may contain keys.
./kptools -l -k kpimg > kp-info 2>/dev/null || fail 'Cannot inspect installed KernelPatch payload'
grep -Fxq "version=$KP_VERSION" kp-info && grep -Fxq 'arch=arm64' kp-info || fail 'Expected ARM64 KernelPatch 0.14.0'
rm -f kp-info
info 'Installed APatch 11307 and KernelPatch 0.14.0: PASS.'
BEFORE=$(hash "$BLOCK")
dd if="$BLOCK" of=boot-template.img bs=1048576 2>/dev/null || fail 'Read-only boot snapshot failed'
[ "$(bytes boot-template.img)" = "$SIZE" ] && [ "$(hash boot-template.img)" = "$BEFORE" ] || fail 'Boot snapshot mismatch'
info 'Read-only boot snapshot: PASS.'
# Validate exact v4 geometry, metadata and footer on both input/output.
check_layout() {
    f=$1; k=$2
    end=$((4096 + (k+4095)/4096*4096))
    [ "$(bytes "$f")" = "$SIZE" ] || fail 'Unexpected full boot size'
    [ "$(dd if="$f" bs=1 count=8 2>/dev/null)" = ANDROID! ] || fail 'Boot magic mismatch'
    for pair in "8:$k" 12:0 16:469762474 20:1584 40:4 1580:0; do
        off=${pair%:*}; val=${pair#*:}
        [ "$(od -An -tu4 -j "$off" -N 4 "$f" | tr -d ' \n')" = "$val" ] || fail 'Boot header mismatch'
    done
    mh=$(dd if="$f" bs=4096 skip=$((end/4096)) count=1 2>/dev/null | dd bs=1 count="$META_SIZE" 2>/dev/null | sha256sum | awk '{print $1}')
    [ "$mh" = "$META_HASH" ] || fail 'Original AVB metadata mismatch'
    footer=$(od -An -v -tx1 -j "$((SIZE-64))" -N 64 "$f" | tr -d ' \n')
    expected=$(printf '415642660000000100000000%016x%016x%016x%056d' "$end" "$end" "$META_SIZE" 0)
    [ "$footer" = "$expected" ] || fail 'AVB footer mismatch'
}
if [ "$MODE" = install ]; then
    check_layout boot-template.img "$STOCK_SIZE"
    # Reproduce the existing stock APatch kernel, without inspecting or printing
    # authentication secrets. Unknown modes/extras or altered stock bytes fail.
    ./kptools unpacknolog boot-template.img >/dev/null 2>&1 || fail 'Original boot unpack failed'
    [ "$(bytes kernel)" = "$STOCK_SIZE" ] || fail 'Unexpected original patched kernel length'
    mv kernel stock-patched
    # Unpatch is not a guaranteed byte-for-byte inverse. Patch the independently
    # verified original firmware kernel instead, then compare the entire result.
    [ -f "$STOCK_REF" ] && [ ! -L "$STOCK_REF" ] || fail 'Missing original firmware reference Image'
    [ "$(bytes "$STOCK_REF")" = "$STOCK_RAW_SIZE" ] && [ "$(hash "$STOCK_REF")" = "$STOCK_RAW_HASH" ] || fail 'Original firmware reference Image mismatch'
    info 'Independent original firmware reference: PASS.'
    ./kptools -p -i "$STOCK_REF" -k kpimg -o stock-reproduced >/dev/null 2>&1 || fail 'Cannot reproduce original APatch mode'
    [ "$(bytes stock-reproduced)" = "$STOCK_SIZE" ] && cmp -s stock-patched stock-reproduced || fail 'Original APatch authentication or extras differ; refusing to replace'
    rm -f stock-patched stock-reproduced
    info 'Original APatch kernel reproduced exactly: PASS.'
else
    check_layout boot-template.img "$PATCHED_SIZE"
fi

# The exact APatch 11307 "su" mode used on this verified LKG supplies no -S/-s
# argument. We do not change authentication on the running device; compare
# the generated bytes to its existing boot and discard on any difference.
./kptools -p -i "$RAW" -k kpimg -o kernel >/dev/null 2>&1 || fail 'Official APatch kernel patching failed'
[ -f kernel ] && [ "$(bytes kernel)" = "$PATCHED_SIZE" ] || fail 'Unexpected patched kernel length'
info 'Automatic APatch kernel preparation: PASS.'
# Official KernelPatch 0.14.0 repack preserves AVB metadata and footer.
# Input is a regular file, not a block device; no flash flag is passed.
./kptools repack boot-template.img >/dev/null 2>&1 || fail 'Official APatch boot repack failed'
[ -f new-boot.img ] && [ "$(bytes new-boot.img)" = "$SIZE" ] || fail 'Repack did not produce a full 192 MiB image'
check_layout new-boot.img "$PATCHED_SIZE"
[ "$(hash "$BLOCK")" = "$BEFORE" ] || fail 'boot_a changed externally during the test; stop'
NEW_HASH=$(hash new-boot.img)
TOOLS_HASH=$(hash kptools)
KP_HASH=$(hash kpimg)
# All three values are device-local; never print or upload them.
printf '%s\n' "$NEW_HASH" "$TOOLS_HASH" "$KP_HASH" > proof
if [ "$MODE" = verify ]; then
    [ "$NEW_HASH" = "$BEFORE" ] && cmp -s boot-template.img new-boot.img || fail 'Reproduced image differs from installed LKG'
    if [ -e "$STATE/lkg-proof" ]; then
        [ -f "$STATE/lkg-proof" ] && [ ! -L "$STATE/lkg-proof" ] && cmp -s proof "$STATE/lkg-proof" || fail 'Existing local LKG proof differs'
    else
        # Hard-link publication is atomic and cannot overwrite an existing file.
        cp proof "$STATE/.proof-new" || fail 'Cannot save local LKG proof'
        ln "$STATE/.proof-new" "$STATE/lkg-proof" || fail 'Cannot publish local LKG proof'
        rm -f "$STATE/.proof-new"
        sync
    fi
    info 'REPRODUCTION PASS: current LKG matches exactly; local proof saved.'
    info 'NO-OP PASS: boot_a unchanged. No reboot needed.'
    exit 0
fi
[ -f "$STATE/lkg-proof" ] && [ ! -L "$STATE/lkg-proof" ] || fail 'Local verified LKG proof missing; no partition written'
cmp -s proof "$STATE/lkg-proof" || fail 'Generated image or APatch components differ from verified local LKG'
info 'Exact local LKG proof and full envelope: PASS.'
# Durable local recovery copy, never overwrite a different existing backup.
BACKUP="$STATE/original-boot.img"
if [ -e "$BACKUP" ]; then
    [ -f "$BACKUP" ] && [ ! -L "$BACKUP" ] && [ "$(bytes "$BACKUP")" = "$SIZE" ] && [ "$(hash "$BACKUP")" = "$BEFORE" ] || fail 'Existing backup differs; preserve it and stop'
else
    cp boot-template.img "$STATE/.backup-new" || fail 'Cannot save recovery backup'
    [ "$(bytes "$STATE/.backup-new")" = "$SIZE" ] && [ "$(hash "$STATE/.backup-new")" = "$BEFORE" ] || fail 'Recovery backup verification failed'
    ln "$STATE/.backup-new" "$BACKUP" || fail 'Cannot publish recovery backup'
    rm -f "$STATE/.backup-new"
    sync
fi
[ "$(getprop ro.boot.slot_suffix)" = _a ] && [ "$(hash "$BLOCK")" = "$BEFORE" ] && [ "$(hash new-boot.img)" = "$NEW_HASH" ] || fail 'Target or candidate changed before write'
info 'Preflight PASS. Installing the exact locally verified LKG to boot_a only.'
writing=1
dd if=new-boot.img of="$BLOCK" bs=1048576 2>/dev/null || fail 'Boot write failed'
sync || fail 'Sync failed'
[ "$(hash "$BLOCK")" = "$NEW_HASH" ] || fail 'Complete readback mismatch'
committed=1
info 'INSTALL PASS: full boot_a readback verified. Reboot manually.'
info 'Original boot backup retained locally. Keep the independent PC recovery backup.'
