#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""PC-side, read-only current PJX110 boot backup. No remote files, reboot,
partition writes, flashing, slot switching or key extraction/upload.
Keep the backup and report local: APatch boot can contain your SuperKey.
"""
import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

RELEASE = "6.1.157-android14-11-o-g00d81d97d759"
FIRMWARE = "16.0.5.1301"
STOCK_SHA = "10021666724f7865aa2caefd06f3b20bf7d5b61446870ca48e10bed3248d858f"
BOOT_SIZE = 201326592
PROPS = ("ro.build.version.ota", "ro.build.version.incremental",
         "ro.build.display.id", "ro.build.version.oplusrom.display",
         "ro.oplus.version.incremental")

def one_device(listing):
    rows = [l.split() for l in listing.splitlines()
            if l.strip() and not l.startswith("List of devices attached")]
    if len(rows) != 1 or len(rows[0]) != 2 or rows[0][1] != "device":
        raise ValueError("connect exactly one authorized Android device")
    return rows[0][0]

def sha_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024*1024), b""):
            h.update(block)
    return h.hexdigest()

def validate_identity(s):
    if s["model"] != "PJX110" or s["boot_completed"] != "1":
        raise ValueError("not a fully booted PJX110")
    if s["slot"] not in ("_a","_b") or s["release"] != RELEASE:
        raise ValueError("wrong slot or kernel release")
    if not any(re.search(r"(?<![0-9.])"+re.escape(FIRMWARE)+r"(?![0-9.])",v)
               for v in s["firmware"].values()):
        raise ValueError("cannot prove expected firmware 16.0.5.1301")
    if not s["proc_version"].startswith("Linux version "+RELEASE+" ("):
        raise ValueError("invalid kernel identity")
    if "(ace3pro@ace3pro-" in s["proc_version"]:
        raise ValueError("candidate running; restore current APatch baseline first")

class ADB:
    def __init__(self, exe):
        self.exe = exe
        self.serial = one_device(self._text([exe,"devices"]))

    @staticmethod
    def _text(args):
        r = subprocess.run(args, capture_output=True, check=True, timeout=90)
        return r.stdout.decode("utf-8",errors="strict").strip()

    def shell(self, command, root=False):
        if root:
            command = "su -c " + shlex.quote(command)
        return self._text([self.exe,"-s",self.serial,"shell",command])

    def identity(self):
        prop = lambda name: self.shell("getprop "+name)
        return {"model":prop("ro.product.model"),
                "boot_completed":prop("sys.boot_completed"),
                "slot":prop("ro.boot.slot_suffix"),
                "release":self.shell("uname -r"),
                "proc_version":self.shell("cat /proc/version"),
                "firmware":{p:prop(p) for p in PROPS},
                "device_state":prop("ro.boot.vbmeta.device_state")}

    def block_size(self, block):
        return int(self.shell("blockdev --getsize64 "+block, root=True))

    def block_hash(self, block):
        value = self.shell("sha256sum "+block, root=True).split()
        if len(value) != 2 or value[1] != block or not re.fullmatch("[0-9a-f]{64}",value[0]):
            raise ValueError("invalid device block hash")
        return value[0]

    def copy(self, block, path):
        # Write binary stdout directly using Python, not CMD/PowerShell redirection.
        # Drop remote dd diagnostics; size + two device hashes detect any truncation.
        cmd = "su -c "+shlex.quote("dd if="+block+" bs=1048576 2>/dev/null")
        with path.open("xb") as f:
            subprocess.run([self.exe,"-s",self.serial,"exec-out",cmd],
                           stdout=f,stderr=subprocess.PIPE,check=True,timeout=300)

def capture(adb, destination):
    before = adb.identity()
    validate_identity(before)
    if not re.match(r"^uid=0(?:\(|\s|$)", adb.shell("id",root=True)):
        raise ValueError("Root permission not granted")
    block = "/dev/block/by-name/boot"+before["slot"]
    if adb.block_size(block) != BOOT_SIZE:
        raise ValueError("unexpected active boot partition size")
    expected = adb.block_hash(block)
    if expected == STOCK_SHA:
        raise ValueError("active boot equals stock; cannot prove current APatch backup")
    destination = Path(destination)
    destination.parent.mkdir(parents=True,exist_ok=True)
    # Create a private staging directory; publish no partial image as a recovery file.
    with tempfile.TemporaryDirectory(prefix=".pjx110-",dir=destination.parent) as tmp:
        path = Path(tmp)/"boot.img"
        adb.copy(block,path)
        if path.stat().st_size != BOOT_SIZE or sha_file(path) != expected:
            raise ValueError("backup size or SHA256 mismatch")
        after = adb.identity()
        validate_identity(after)
        if after != before or adb.block_size(block) != BOOT_SIZE or adb.block_hash(block) != expected:
            raise ValueError("device identity or boot changed during backup")
        with path.open("rb") as f:
            if f.read(8) != b"ANDROID!":
                raise ValueError("backup is not Android boot")
        # Refuse overwrite of any existing directory. Move only verified data.
        destination.mkdir(mode=0o700,exist_ok=False)
        image = destination/("current-apatch-boot"+before["slot"]+".img")
        try:
            os.replace(path,image)
            report = {"status":"VERIFIED_LOCAL_BACKUP","image":image.name,
                      "image_bytes":BOOT_SIZE,"image_sha256":expected,
                      "baseline":before,"root_uid_verified":True,
                      "temporary_boot_allowed":False,"flash_allowed":False,
                      "scope":"verified active boot bytes, not proof of bootloader recovery"}
            (destination/"backup-report.json").write_text(json.dumps(report,indent=2)+"\n",
                                                         encoding="utf-8")
        except BaseException:
            # Don't claim verified report if publication failed.
            shutil.rmtree(destination)
            raise
    return report

def verify_existing(adb, image):
    """Reuse an existing full partition backup, without copying from device."""
    image = Path(image)
    before = adb.identity()
    validate_identity(before)
    if not re.match(r"^uid=0(?:\(|\s|$)", adb.shell("id",root=True)):
        raise ValueError("Root permission not granted")
    block = "/dev/block/by-name/boot"+before["slot"]
    if adb.block_size(block) != BOOT_SIZE or image.stat().st_size != BOOT_SIZE:
        raise ValueError("existing backup or active partition is not the expected full size")
    expected = adb.block_hash(block)
    if expected == STOCK_SHA:
        raise ValueError("active boot equals stock; APatch backup not established")
    with image.open("rb") as f:
        if f.read(8) != b"ANDROID!":
            raise ValueError("not Android boot")
    if sha_file(image) != expected:
        raise ValueError("existing backup differs from current active boot")
    after = adb.identity()
    validate_identity(after)
    if after != before or adb.block_size(block) != BOOT_SIZE or adb.block_hash(block) != expected:
        raise ValueError("device identity or boot changed during verification")
    return {"status":"VERIFIED_EXISTING_BACKUP","image":image.name,
            "image_bytes":BOOT_SIZE,"image_sha256":expected,
            "baseline":before,"root_uid_verified":True,
            "temporary_boot_allowed":False,"flash_allowed":False,
            "scope":"existing local image matches active boot bytes; no copy or recovery proof"}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--adb",default="adb",help="adb executable path")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output",type=Path,help="new LOCAL backup directory")
    mode.add_argument("--verify-existing",type=Path,help="existing full boot backup; no new backup")
    a = p.parse_args()
    try:
        if a.verify_existing is not None:
            report = verify_existing(ADB(a.adb),a.verify_existing)
        else:
            if a.output.exists():
                raise ValueError("output directory already exists; choose a new directory")
            report = capture(ADB(a.adb),a.output)
        print(report["status"])
        print("Slot:",report["baseline"]["slot"])
        print("Bytes:",report["image_bytes"])
        print("SHA256:",report["image_sha256"])
        print("Keep the image PRIVATE. Do not upload it.")
        print("No reboot, flash, or partition changes requested.")
    except (OSError,ValueError,KeyError,subprocess.SubprocessError) as exc:
        p.exit(1,"BLOCKED: "+str(exc)+"\n")

if __name__ == "__main__":
    main()
