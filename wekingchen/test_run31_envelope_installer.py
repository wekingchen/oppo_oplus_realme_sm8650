"""Exercise the exact installer control flow against regular-file block fixtures.
No real block device is opened; only fixed paths/lengths are substituted.
"""
import hashlib
import os
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parent / "installer/run31-envelope-anykernel.sh"
BANNER = b"Linux version 6.1.157-android14-11-o-g00d81d97d759 (ace3pro@ace3pro-4d02162818eb-48477676399-1)"
STOCK = b"6.1.157-android14-11-o-g00d81d97d759 (build-user@build-host)"
SIZE = 32768
IMAGE_SIZE = 8192
KERNEL_SIZE = 4096
def digest(data):
    return hashlib.sha256(data).hexdigest()

class EnvelopeInstallerTests(unittest.TestCase):
    def fixture(self, root, scenario):
        old = b"O" * SIZE
        image = bytearray(IMAGE_SIZE)
        image[:8] = b"ANDROID!"
        for offset, value in ((8,KERNEL_SIZE),(12,0),(20,1584),(40,4),(1580,0)):
            struct.pack_into("<I", image, offset, value)
        image[4096:4096+len(BANNER)] = BANNER
        if scenario == "wrong_banner":
            image[4096:4096+len(BANNER)] = b"X"*len(BANNER)
        compact = bytes(image)
        meta = b"AVB0" + bytes(2492)
        footer = struct.pack(">4sIIQQQ28s", b"AVBf", 1, 0, IMAGE_SIZE, IMAGE_SIZE, len(meta), bytes(28))
        full = bytearray(compact + meta + bytes(SIZE-IMAGE_SIZE-len(meta)-64) + footer)
        if scenario == "missing_footer": full[-64:] = bytes(64)
        if scenario == "wrong_footer": full[-44] ^= 1
        if scenario == "wrong_meta": full[IMAGE_SIZE+10] ^= 1
        if scenario == "wrong_prefix": full[4096+len(BANNER)+1] ^= 1
        if scenario == "compact_only": full = bytearray(compact)
        block, inp, manifest = [root/x for x in ("block", "image", "manifest")]
        block.write_bytes(old)
        inp.write_bytes(full)
        old_hash = digest(old)
        new_hash = digest(full)
        if scenario == "wrong_old": old_hash = "0"*64
        if scenario == "wrong_new": new_hash = "0"*64
        manifest.write_text(old_hash+"\n"+new_hash+"\n"+digest(compact)+"\n")
        (root/"version").write_bytes(STOCK)
        raw_states = {
            "raw_unlock": 'androidboot.vbmeta.device_state = "unlocked"\nandroidboot.verifiedbootstate = "orange"\n',
            "raw_locked": 'androidboot.flash.locked = "1"\n',
            "raw_conflict": 'androidboot.flash.locked = "1"\nandroidboot.verifiedbootstate = "orange"\n',
        }
        (root/"bootconfig").write_text(raw_states.get(scenario, ""))
        (root/"cmdline").write_text("androidboot.verifiedbootstate=orange" if scenario == "cmdline_unlock" else "")
        prop_state = "unlocked"
        verified_state = ""
        if scenario in ("raw_unlock", "cmdline_unlock", "raw_locked", "raw_conflict"):
            prop_state = "locked" if scenario in ("raw_unlock", "cmdline_unlock") else "unlocked"
        if scenario in ("prop_orange", "unknown_unlock", "prop_conflict"):
            prop_state = "locked" if scenario == "prop_conflict" else ""
            verified_state = "orange" if scenario != "unknown_unlock" else ""
        (root/"bin").mkdir()
        (root/"tmp").mkdir()
        def tool(name, code):
            p = root/"bin"/name
            p.write_text("#!/bin/sh\n"+code+"\n")
            p.chmod(0o755)
        tool("id", "echo 0")
        tool("sync", "exit 0")
        tool("blockdev", "echo "+str(SIZE))
        slot = "_b" if scenario == "wrong_slot" else "_a"
        ota = "wrong" if scenario == "wrong_ota" else "PJX110_11.F.18_2180_202610152246"
        tool("getprop", f"""case "$1" in
sys.boot_completed) echo 1;;
ro.product.model) echo PJX110;;
ro.build.version.ota) echo {ota};;
ro.boot.slot_suffix) echo {slot};;
ro.boot.vbmeta.device_state) echo {prop_state};;
ro.boot.verifiedbootstate) echo {verified_state};;
esac""")
        if scenario == "write_failure":
            tool("dd", f"""for a in "$@"; do
if [ "$a" = "of={block}" ] && [ ! -f "{root}/failed" ]; then
    touch "{root}/failed"
    printf 'partial' > "{block}"
    exit 1
fi
done
exec /bin/dd "$@" """)
        if scenario == "readback_failure":
            tool("dd", f"""for a in "$@"; do
if [ "$a" = "of={block}" ] && [ ! -f "{root}/failed" ]; then
    touch "{root}/failed"
    printf 'corrupt' > "{block}"
    exit 0
fi
done
exec /bin/dd "$@" """)
        s = SCRIPT.read_text()
        substitutions = {
            "BLOCK=/dev/block/by-name/boot_a": f"BLOCK={block}",
            "INPUT=/data/media/0/Download/boot-run31-apatch-envelope-HOLD.img": f"INPUT={inp}",
            "MANIFEST=/data/media/0/Download/run31-envelope-install-sha256.txt": f"MANIFEST={manifest}",
            "SIZE=201326592": f"SIZE={SIZE}",
            "IMAGE_SIZE=36483072": f"IMAGE_SIZE={IMAGE_SIZE}",
            "KERNEL_SIZE=36475488": f"KERNEL_SIZE={KERNEL_SIZE}",
            "META_HASH=87bfc36292750103a596bf8073b2d1f6a79872f80ad80cddfb059c0d577cd97c": f"META_HASH={digest(meta)}",
            " /proc/version": f" {root}/version",
            "BOOTCONFIG=/proc/bootconfig": f"BOOTCONFIG={root}/bootconfig",
            "CMDLINE=/proc/cmdline": f"CMDLINE={root}/cmdline",
            '[ -b "$BLOCK" ]': '[ -f "$BLOCK" ]',
            "/data/local/tmp/pjx110-run31.XXXXXX": f"{root}/tmp/pjx110-run31.XXXXXX"
        }
        for a,b in substitutions.items():
            self.assertEqual(s.count(a),1)
            s=s.replace(a,b)
        self.assertNotIn("/dev/block/",s)
        p=root/"install.sh"
        p.write_text(s)
        env=dict(os.environ, PATH=str(root/"bin")+":"+os.environ["PATH"])
        with (root/"ui.log").open("w") as ui:
            env["OUTFD"] = str(ui.fileno())
            result=subprocess.run(["/bin/sh",str(p)],env=env,pass_fds=(ui.fileno(),),capture_output=True,text=True,timeout=20)
        lines=(root/"ui.log").read_text().splitlines()
        self.assertTrue(lines, result.stderr)
        for line in lines:
            self.assertTrue(line.startswith("ui_print "), repr(line))
            self.assertGreaterEqual(len(line),9)
            self.assertTrue(line[9:])
        return result,block.read_bytes(),old,bytes(full),list((root/"tmp").iterdir())
    def test_no_repack_or_padding(self):
        source=SCRIPT.read_text()
        self.assertNotIn("if=/dev/zero",source)
        self.assertNotIn('>> "$WORK/boot-new.img"',source)
        self.assertEqual(source.count('of="$BLOCK"'),2)
    def test_envelope_refusals_even_with_matching_full_hash(self):
        for scenario in ("missing_footer","wrong_footer","wrong_meta","wrong_prefix","compact_only"):
            with self.subTest(scenario=scenario),tempfile.TemporaryDirectory() as tmp:
                r,actual,old,new,remaining=self.fixture(Path(tmp),scenario)
                self.assertNotEqual(r.returncode,0,r.stderr)
                self.assertEqual(actual,old)
                self.assertNotIn("Preflight PASS",r.stderr)
                self.assertFalse(remaining)
    def test_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            r,actual,old,new,remaining=self.fixture(Path(tmp),"success")
            self.assertEqual(r.returncode,0,r.stderr)
            self.assertEqual(actual,new)
            self.assertIn("INSTALL PASS",r.stderr)
            self.assertFalse(remaining)
    def test_alternative_unlock_evidence(self):
        for scenario in ("raw_unlock", "cmdline_unlock", "prop_orange"):
            with self.subTest(scenario=scenario),tempfile.TemporaryDirectory() as tmp:
                r,actual,old,new,remaining=self.fixture(Path(tmp),scenario)
                self.assertEqual(r.returncode,0,r.stderr)
                self.assertEqual(actual,new)
                self.assertIn("INSTALL PASS",r.stderr)
                self.assertFalse(remaining)
    def test_preflight_refusals(self):
        for scenario in ("wrong_old","wrong_new","wrong_banner","wrong_slot","wrong_ota","raw_locked","raw_conflict","unknown_unlock","prop_conflict"):
            with self.subTest(scenario=scenario),tempfile.TemporaryDirectory() as tmp:
                r,actual,old,new,remaining=self.fixture(Path(tmp),scenario)
                self.assertNotEqual(r.returncode,0,r.stderr)
                self.assertEqual(actual,old)
                self.assertNotIn("Preflight PASS",r.stderr)
                self.assertFalse(remaining)
    def test_write_and_readback_failure_rollback(self):
        for scenario in ("write_failure","readback_failure"):
            with self.subTest(scenario=scenario),tempfile.TemporaryDirectory() as tmp:
                r,actual,old,new,remaining=self.fixture(Path(tmp),scenario)
                self.assertNotEqual(r.returncode,0,r.stderr)
                self.assertEqual(actual,old)
                self.assertIn("restored and verified",r.stderr)
                self.assertFalse(remaining)

if __name__ == "__main__":
    unittest.main()
