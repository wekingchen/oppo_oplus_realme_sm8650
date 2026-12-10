#!/system/bin/sh
# PJX110 Run31, private on-device APatch image installer for Kernel Flasher.
# SPDX-License-Identifier: GPL-2.0-only
properties() { '
kernel.string=Ace 3 Pro 1301 / Run31 APatch installer r2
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
# Fixed first-install scope; do not infer a target from flasher UI.
BLOCK=/dev/block/by-name/boot_a
INPUT=/data/media/0/Download/boot-run31-apatch.img
MANIFEST=/data/media/0/Download/run31-install-sha256.txt
SIZE=201326592
IMAGE_SIZE=36483072
KERNEL_SIZE=36475488
BANNER='Linux version 6.1.157-android14-11-o-g00d81d97d759 (ace3pro@ace3pro-4d02162818eb-48477676399-1)'
OTA=PJX110_11.F.18_2180_202610152246
# Upstream AK3 wrapper invokes ash in Android boot mode. No core repack,
# AVB patching, module installation, or arbitrary target selection.
# Mirror messages to the AK3 UI protocol and saved stderr log.
info() {
    printf '%s\n' "$*" >&2
    case "${OUTFD:-}" in
        ''|*[!0-9]*) ;;
        *) printf 'ui_print %s\nui_print\n' "$*" >> "/proc/self/fd/$OUTFD" 2>/dev/null || : ;;
    esac
}
fail() { info "ERROR: $*"; exit 1; }
# Read only the relevant bootloader-provided keys, never modify properties.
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
is_hash() { [ "${#1}" = 64 ] && printf '%s\n' "$1" | grep -Eq '^[0-9a-f]{64}$'; }
[ "$(id -u)" = 0 ] || fail 'Root required'
[ "$(getprop sys.boot_completed)" = 1 ] || fail 'Android boot mode required'
[ "$(getprop ro.product.model)" = PJX110 ] || fail 'Wrong model'
[ "$(getprop ro.build.version.ota)" = "$OTA" ] || fail 'Wrong OTA'
[ "$(getprop ro.boot.slot_suffix)" = _a ] || fail 'Only the verified active A slot is supported'
unlock_check
grep -Fq '6.1.157-android14-11-o-g00d81d97d759 (build-user@build-host)' /proc/version || fail 'Start from the original APatch kernel'
[ -b "$BLOCK" ] || fail 'Missing boot_a block device'
[ "$(blockdev --getsize64 "$BLOCK")" = "$SIZE" ] || fail 'Unexpected boot partition size'
[ -f "$INPUT" ] && [ ! -L "$INPUT" ] || fail 'Missing local APatch-patched Run31 image'
[ -f "$MANIFEST" ] && [ ! -L "$MANIFEST" ] || fail 'Missing local two-line SHA256 manifest'
[ "$(wc -c < "$MANIFEST" | tr -d ' ')" -le 134 ] || fail 'Invalid SHA256 manifest size'
OLD_HASH=$(sed -n '1p' "$MANIFEST" | tr -d '\r')
NEW_HASH=$(sed -n '2p' "$MANIFEST" | tr -d '\r')
[ "$(awk 'END {print NR}' "$MANIFEST")" = 2 ] || fail 'Manifest must have exactly two lines'
is_hash "$OLD_HASH" && is_hash "$NEW_HASH" || fail 'Invalid SHA256 manifest'
[ "$OLD_HASH" != "$NEW_HASH" ] || fail 'Unexpected identical hashes'
[ "$(hash "$BLOCK")" = "$OLD_HASH" ] || fail 'boot_a differs from local recovery backup'
# Stage private data outside AKHOME so the AK3 debugging archive cannot include it.
WORK=$(mktemp -d /data/local/tmp/pjx110-run31.XXXXXX) || fail 'Private staging failed'
writing=0
committed=0
cleanup() {
    rc=$?
    trap - 0 HUP INT TERM
    if [ "$writing" = 1 ] && [ "$committed" = 0 ]; then
        info 'Write or verification failed; restoring verified original boot_a'
        if dd if="$WORK/rollback.img" of="$BLOCK" bs=1048576 2>/dev/null &&
           sync && [ "$(hash "$BLOCK")" = "$OLD_HASH" ]; then
            info 'Original boot_a restored and verified. Installation FAILED.'
        else
            info 'ROLLBACK FAILED: DO NOT REBOOT normally. Restore the PC backup in fastboot.'
            info "Temporary original image retained at $WORK/rollback.img"
            exit 1
        fi
        rc=1
    fi
    rm -rf "$WORK"
    exit "$rc"
}
trap cleanup 0
trap 'exit 1' HUP INT TERM
info 'Device, OTA, slot, original boot hash: PASS. Checking private image...'
# Copy before checking hashes: never flash a mutable shared-storage file.
cp "$INPUT" "$WORK/boot-new.img" || fail 'Copy failed'
[ "$(wc -c < "$WORK/boot-new.img" | tr -d ' ')" = "$IMAGE_SIZE" ] || fail 'Unexpected patched image length'
[ "$(hash "$WORK/boot-new.img")" = "$NEW_HASH" ] || fail 'Local patched image hash mismatch'
[ "$(dd if="$WORK/boot-new.img" bs=1 count=8 2>/dev/null)" = ANDROID! ] || fail 'Not an Android boot image'
word() { od -An -tu4 -j "$1" -N 4 "$WORK/boot-new.img" | tr -d ' \n'; }
[ "$(word 8)" = "$KERNEL_SIZE" ] && [ "$(word 12)" = 0 ] && [ "$(word 20)" = 1584 ] &&
[ "$(word 40)" = 4 ] && [ "$(word 1580)" = 0 ] || fail 'Unexpected v4 boot layout'
grep -aFq "$BANNER" "$WORK/boot-new.img" || fail 'Not the tested Run31 build'
# Pad to the entire physical partition, removing any obsolete AVB footer.
# Exactly 4096-byte aligned, no OEM signing key or vbmeta edits.
[ $(( (SIZE-IMAGE_SIZE)%4096 )) = 0 ] || fail 'Padding alignment'
dd if=/dev/zero bs=4096 count=$(( (SIZE-IMAGE_SIZE)/4096 )) >> "$WORK/boot-new.img" 2>/dev/null || fail 'Padding failed'
[ "$(wc -c < "$WORK/boot-new.img" | tr -d ' ')" = "$SIZE" ] || fail 'Padded length mismatch'
info 'Image checks passed. Preparing rollback snapshot...'
FULL_HASH=$(hash "$WORK/boot-new.img")
is_hash "$FULL_HASH" || fail 'Padded image hash failed'
dd if="$BLOCK" of="$WORK/rollback.img" bs=1048576 2>/dev/null || fail 'Rollback snapshot failed'
[ "$(wc -c < "$WORK/rollback.img" | tr -d ' ')" = "$SIZE" ] || fail 'Rollback length mismatch'
[ "$(hash "$WORK/rollback.img")" = "$OLD_HASH" ] || fail 'Rollback snapshot hash mismatch'
[ "$(getprop ro.boot.slot_suffix)" = _a ] && [ "$(hash "$BLOCK")" = "$OLD_HASH" ] || fail 'Target changed during staging'
info 'Preflight PASS. Installing the locally tested APatch Run31 image to boot_a only.'
writing=1
dd if="$WORK/boot-new.img" of="$BLOCK" bs=1048576 2>/dev/null || fail 'boot_a write failed'
sync || fail 'sync failed'
[ "$(hash "$BLOCK")" = "$FULL_HASH" ] || fail 'Full partition readback SHA256 mismatch'
committed=1
info 'INSTALL PASS: full boot_a readback verified. Reboot manually.'
info 'Keep the original PC boot_a backup. No other partition was written.'

    negative='^androidboot\.(vbmeta\.device_state=locked|flash\.locked=1|verifiedbootstate=(green|yellow|red))
hash() { sha256sum "$1" | awk '{print $1}'; }
is_hash() { [ "${#1}" = 64 ] && printf '%s\n' "$1" | grep -Eq '^[0-9a-f]{64}$'; }
[ "$(id -u)" = 0 ] || fail 'Root required'
[ "$(getprop sys.boot_completed)" = 1 ] || fail 'Android boot mode required'
[ "$(getprop ro.product.model)" = PJX110 ] || fail 'Wrong model'
[ "$(getprop ro.build.version.ota)" = "$OTA" ] || fail 'Wrong OTA'
[ "$(getprop ro.boot.slot_suffix)" = _a ] || fail 'Only the verified active A slot is supported'
[ "$(getprop ro.boot.vbmeta.device_state)" = unlocked ] || [ "$(getprop ro.boot.flash.locked)" = 0 ] || fail 'Unlocked bootloader not confirmed'
grep -Fq '6.1.157-android14-11-o-g00d81d97d759 (build-user@build-host)' /proc/version || fail 'Start from the original APatch kernel'
[ -b "$BLOCK" ] || fail 'Missing boot_a block device'
[ "$(blockdev --getsize64 "$BLOCK")" = "$SIZE" ] || fail 'Unexpected boot partition size'
[ -f "$INPUT" ] && [ ! -L "$INPUT" ] || fail 'Missing local APatch-patched Run31 image'
[ -f "$MANIFEST" ] && [ ! -L "$MANIFEST" ] || fail 'Missing local two-line SHA256 manifest'
[ "$(wc -c < "$MANIFEST" | tr -d ' ')" -le 134 ] || fail 'Invalid SHA256 manifest size'
OLD_HASH=$(sed -n '1p' "$MANIFEST" | tr -d '\r')
NEW_HASH=$(sed -n '2p' "$MANIFEST" | tr -d '\r')
[ "$(awk 'END {print NR}' "$MANIFEST")" = 2 ] || fail 'Manifest must have exactly two lines'
is_hash "$OLD_HASH" && is_hash "$NEW_HASH" || fail 'Invalid SHA256 manifest'
[ "$OLD_HASH" != "$NEW_HASH" ] || fail 'Unexpected identical hashes'
[ "$(hash "$BLOCK")" = "$OLD_HASH" ] || fail 'boot_a differs from local recovery backup'
# Stage private data outside AKHOME so the AK3 debugging archive cannot include it.
WORK=$(mktemp -d /data/local/tmp/pjx110-run31.XXXXXX) || fail 'Private staging failed'
writing=0
committed=0
cleanup() {
    rc=$?
    trap - 0 HUP INT TERM
    if [ "$writing" = 1 ] && [ "$committed" = 0 ]; then
        info 'Write or verification failed; restoring verified original boot_a'
        if dd if="$WORK/rollback.img" of="$BLOCK" bs=1048576 2>/dev/null &&
           sync && [ "$(hash "$BLOCK")" = "$OLD_HASH" ]; then
            info 'Original boot_a restored and verified. Installation FAILED.'
        else
            info 'ROLLBACK FAILED: DO NOT REBOOT normally. Restore the PC backup in fastboot.'
            info "Temporary original image retained at $WORK/rollback.img"
            exit 1
        fi
        rc=1
    fi
    rm -rf "$WORK"
    exit "$rc"
}
trap cleanup 0
trap 'exit 1' HUP INT TERM
# Copy before checking hashes: never flash a mutable shared-storage file.
cp "$INPUT" "$WORK/boot-new.img" || fail 'Copy failed'
[ "$(wc -c < "$WORK/boot-new.img" | tr -d ' ')" = "$IMAGE_SIZE" ] || fail 'Unexpected patched image length'
[ "$(hash "$WORK/boot-new.img")" = "$NEW_HASH" ] || fail 'Local patched image hash mismatch'
[ "$(dd if="$WORK/boot-new.img" bs=1 count=8 2>/dev/null)" = ANDROID! ] || fail 'Not an Android boot image'
word() { od -An -tu4 -j "$1" -N 4 "$WORK/boot-new.img" | tr -d ' \n'; }
[ "$(word 8)" = "$KERNEL_SIZE" ] && [ "$(word 12)" = 0 ] && [ "$(word 20)" = 1584 ] &&
[ "$(word 40)" = 4 ] && [ "$(word 1580)" = 0 ] || fail 'Unexpected v4 boot layout'
grep -aFq "$BANNER" "$WORK/boot-new.img" || fail 'Not the tested Run31 build'
# Pad to the entire physical partition, removing any obsolete AVB footer.
# Exactly 4096-byte aligned, no OEM signing key or vbmeta edits.
[ $(( (SIZE-IMAGE_SIZE)%4096 )) = 0 ] || fail 'Padding alignment'
dd if=/dev/zero bs=4096 count=$(( (SIZE-IMAGE_SIZE)/4096 )) >> "$WORK/boot-new.img" 2>/dev/null || fail 'Padding failed'
[ "$(wc -c < "$WORK/boot-new.img" | tr -d ' ')" = "$SIZE" ] || fail 'Padded length mismatch'
FULL_HASH=$(hash "$WORK/boot-new.img")
is_hash "$FULL_HASH" || fail 'Padded image hash failed'
dd if="$BLOCK" of="$WORK/rollback.img" bs=1048576 2>/dev/null || fail 'Rollback snapshot failed'
[ "$(wc -c < "$WORK/rollback.img" | tr -d ' ')" = "$SIZE" ] || fail 'Rollback length mismatch'
[ "$(hash "$WORK/rollback.img")" = "$OLD_HASH" ] || fail 'Rollback snapshot hash mismatch'
[ "$(getprop ro.boot.slot_suffix)" = _a ] && [ "$(hash "$BLOCK")" = "$OLD_HASH" ] || fail 'Target changed during staging'
info 'Preflight PASS. Installing the locally tested APatch Run31 image to boot_a only.'
writing=1
dd if="$WORK/boot-new.img" of="$BLOCK" bs=1048576 2>/dev/null || fail 'boot_a write failed'
sync || fail 'sync failed'
[ "$(hash "$BLOCK")" = "$FULL_HASH" ] || fail 'Full partition readback SHA256 mismatch'
committed=1
info 'INSTALL PASS: full boot_a readback verified. Reboot manually.'
info 'Keep the original PC boot_a backup. No other partition was written.'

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
is_hash() { [ "${#1}" = 64 ] && printf '%s\n' "$1" | grep -Eq '^[0-9a-f]{64}$'; }
[ "$(id -u)" = 0 ] || fail 'Root required'
[ "$(getprop sys.boot_completed)" = 1 ] || fail 'Android boot mode required'
[ "$(getprop ro.product.model)" = PJX110 ] || fail 'Wrong model'
[ "$(getprop ro.build.version.ota)" = "$OTA" ] || fail 'Wrong OTA'
[ "$(getprop ro.boot.slot_suffix)" = _a ] || fail 'Only the verified active A slot is supported'
[ "$(getprop ro.boot.vbmeta.device_state)" = unlocked ] || [ "$(getprop ro.boot.flash.locked)" = 0 ] || fail 'Unlocked bootloader not confirmed'
grep -Fq '6.1.157-android14-11-o-g00d81d97d759 (build-user@build-host)' /proc/version || fail 'Start from the original APatch kernel'
[ -b "$BLOCK" ] || fail 'Missing boot_a block device'
[ "$(blockdev --getsize64 "$BLOCK")" = "$SIZE" ] || fail 'Unexpected boot partition size'
[ -f "$INPUT" ] && [ ! -L "$INPUT" ] || fail 'Missing local APatch-patched Run31 image'
[ -f "$MANIFEST" ] && [ ! -L "$MANIFEST" ] || fail 'Missing local two-line SHA256 manifest'
[ "$(wc -c < "$MANIFEST" | tr -d ' ')" -le 134 ] || fail 'Invalid SHA256 manifest size'
OLD_HASH=$(sed -n '1p' "$MANIFEST" | tr -d '\r')
NEW_HASH=$(sed -n '2p' "$MANIFEST" | tr -d '\r')
[ "$(awk 'END {print NR}' "$MANIFEST")" = 2 ] || fail 'Manifest must have exactly two lines'
is_hash "$OLD_HASH" && is_hash "$NEW_HASH" || fail 'Invalid SHA256 manifest'
[ "$OLD_HASH" != "$NEW_HASH" ] || fail 'Unexpected identical hashes'
[ "$(hash "$BLOCK")" = "$OLD_HASH" ] || fail 'boot_a differs from local recovery backup'
# Stage private data outside AKHOME so the AK3 debugging archive cannot include it.
WORK=$(mktemp -d /data/local/tmp/pjx110-run31.XXXXXX) || fail 'Private staging failed'
writing=0
committed=0
cleanup() {
    rc=$?
    trap - 0 HUP INT TERM
    if [ "$writing" = 1 ] && [ "$committed" = 0 ]; then
        info 'Write or verification failed; restoring verified original boot_a'
        if dd if="$WORK/rollback.img" of="$BLOCK" bs=1048576 2>/dev/null &&
           sync && [ "$(hash "$BLOCK")" = "$OLD_HASH" ]; then
            info 'Original boot_a restored and verified. Installation FAILED.'
        else
            info 'ROLLBACK FAILED: DO NOT REBOOT normally. Restore the PC backup in fastboot.'
            info "Temporary original image retained at $WORK/rollback.img"
            exit 1
        fi
        rc=1
    fi
    rm -rf "$WORK"
    exit "$rc"
}
trap cleanup 0
trap 'exit 1' HUP INT TERM
# Copy before checking hashes: never flash a mutable shared-storage file.
cp "$INPUT" "$WORK/boot-new.img" || fail 'Copy failed'
[ "$(wc -c < "$WORK/boot-new.img" | tr -d ' ')" = "$IMAGE_SIZE" ] || fail 'Unexpected patched image length'
[ "$(hash "$WORK/boot-new.img")" = "$NEW_HASH" ] || fail 'Local patched image hash mismatch'
[ "$(dd if="$WORK/boot-new.img" bs=1 count=8 2>/dev/null)" = ANDROID! ] || fail 'Not an Android boot image'
word() { od -An -tu4 -j "$1" -N 4 "$WORK/boot-new.img" | tr -d ' \n'; }
[ "$(word 8)" = "$KERNEL_SIZE" ] && [ "$(word 12)" = 0 ] && [ "$(word 20)" = 1584 ] &&
[ "$(word 40)" = 4 ] && [ "$(word 1580)" = 0 ] || fail 'Unexpected v4 boot layout'
grep -aFq "$BANNER" "$WORK/boot-new.img" || fail 'Not the tested Run31 build'
# Pad to the entire physical partition, removing any obsolete AVB footer.
# Exactly 4096-byte aligned, no OEM signing key or vbmeta edits.
[ $(( (SIZE-IMAGE_SIZE)%4096 )) = 0 ] || fail 'Padding alignment'
dd if=/dev/zero bs=4096 count=$(( (SIZE-IMAGE_SIZE)/4096 )) >> "$WORK/boot-new.img" 2>/dev/null || fail 'Padding failed'
[ "$(wc -c < "$WORK/boot-new.img" | tr -d ' ')" = "$SIZE" ] || fail 'Padded length mismatch'
FULL_HASH=$(hash "$WORK/boot-new.img")
is_hash "$FULL_HASH" || fail 'Padded image hash failed'
dd if="$BLOCK" of="$WORK/rollback.img" bs=1048576 2>/dev/null || fail 'Rollback snapshot failed'
[ "$(wc -c < "$WORK/rollback.img" | tr -d ' ')" = "$SIZE" ] || fail 'Rollback length mismatch'
[ "$(hash "$WORK/rollback.img")" = "$OLD_HASH" ] || fail 'Rollback snapshot hash mismatch'
[ "$(getprop ro.boot.slot_suffix)" = _a ] && [ "$(hash "$BLOCK")" = "$OLD_HASH" ] || fail 'Target changed during staging'
info 'Preflight PASS. Installing the locally tested APatch Run31 image to boot_a only.'
writing=1
dd if="$WORK/boot-new.img" of="$BLOCK" bs=1048576 2>/dev/null || fail 'boot_a write failed'
sync || fail 'sync failed'
[ "$(hash "$BLOCK")" = "$FULL_HASH" ] || fail 'Full partition readback SHA256 mismatch'
committed=1
info 'INSTALL PASS: full boot_a readback verified. Reboot manually.'
info 'Keep the original PC boot_a backup. No other partition was written.'
