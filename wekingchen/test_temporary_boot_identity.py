import copy
import tempfile
import unittest
from pathlib import Path
from tools.temporary_boot_identity import RELEASE, identity, verify_trial

HOST = "ace3pro-0123456789ab-12345-1"
UTS = "#1 SMP PREEMPT Wed Dec  9 14:24:07 UTC 2026"
VERSION = "Linux version " + RELEASE + " (ace3pro@" + HOST + ") (clang version 20) " + UTS
STOCK = "Linux version " + RELEASE + " (stock@builder) (clang version 20) #1 SMP"
def snapshot(version):
    return {"boot_completed":"1", "slot":"_a", "firmware":"PJX110_16.0.5.1301(CN01)",
            "release": RELEASE, "proc_version":version}

class TemporaryBootIdentityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.image = Path(self.tmp.name)/"Image"
        self.compile = self.image.with_name("compile.h")
        self.version = self.image.with_name("utsversion.h")
        self.map = self.image.with_name("System.map")
        self.compile.write_text('#define LINUX_COMPILE_BY "ace3pro"\n'
                                f'#define LINUX_COMPILE_HOST "{HOST}"\n'
                                '#define LINUX_COMPILER "clang version 20"\n')
        self.version.write_text(f'#define UTS_VERSION "{UTS}"\n')
        self.raw = bytes(56)+b"ARMd"+bytes(4)+VERSION.encode()+b"\n\0"
        self.image.write_bytes(self.raw)
        self.map.write_text("ffffffc008000000 T _text\nffffffc008000040 R linux_banner\n")

    def manifest(self):
        return identity(self.image, HOST, self.compile, self.version, self.map)

    def test_identity_and_roundtrip(self):
        meta = self.manifest()
        self.assertEqual(meta["proc_version"], VERSION)
        self.assertFalse(meta["temporary_boot_allowed"])
        self.assertFalse(meta["flash_allowed"])
        result = verify_trial(meta,snapshot(STOCK),snapshot(VERSION),snapshot(STOCK))
        self.assertEqual(result["identity_gate"],"PASS")
        self.assertFalse(result["flash_allowed"])

    def test_wrong_image_or_missing_banner(self):
        for data in (b"ANDROID!"+self.raw, self.raw[:64],
                     self.raw.replace(HOST.encode(),b"wrong"),
                     self.raw.replace(b"#1 SMP",b"#2 SMP")):
            with self.subTest(data=data[:20]):
                self.image.write_bytes(data)
                with self.assertRaises(ValueError):
                    self.manifest()

    def test_false_okay_and_restore_failure(self):
        meta=self.manifest()
        for baseline,trial,restored in ((STOCK,STOCK,STOCK),(VERSION,VERSION,STOCK),
                                        (STOCK,VERSION,VERSION)):
            with self.assertRaises(ValueError):
                verify_trial(meta,snapshot(baseline),snapshot(trial),snapshot(restored))

    def test_changed_slot_firmware_or_incomplete_boot(self):
        meta=self.manifest()
        for key,value in (("slot","_b"),("firmware","PJX110_16.0.5.701(CN01)"),
                          ("boot_completed","0"),("release","6.1.158")):
            trial=snapshot(VERSION)
            trial[key]=value
            with self.assertRaises(ValueError):
                verify_trial(meta,snapshot(STOCK),trial,snapshot(STOCK))

    def test_invalid_metadata(self):
        meta=self.manifest()
        for key,value in (("build_host","wrong"),("image_sha256","bad"),
                          ("proc_version",STOCK),("schema",2)):
            invalid=copy.deepcopy(meta)
            invalid[key]=value
            with self.assertRaises(ValueError):
                verify_trial(invalid,snapshot(STOCK),snapshot(VERSION),snapshot(STOCK))

    def test_real_weak_banner_shape_does_not_mask_final_symbol(self):
        # Run24 retained the weak "# SMP PREEMPT " banner as well as
        # the final "#1 SMP PREEMPT Wed Dec  9 ..." string.
        weak = VERSION.replace(UTS, "# SMP PREEMPT ").encode()+b"\n\0"
        header = self.raw[:64]
        self.image.write_bytes(header+weak+VERSION.encode()+b"\n\0")
        addr = 0xffffffc008000040+len(weak)
        self.map.write_text(f"ffffffc008000000 T _text\n{addr:x} R linux_banner\n")
        self.assertEqual(self.manifest()["proc_version"], VERSION)
        self.map.write_text("ffffffc008000000 T _text\nffffffc008000040 R linux_banner\n")
        with self.assertRaises(ValueError):
            self.manifest()

    def test_missing_weak_or_mismatched_symbol_and_generated_version(self):
        for map_text in ("ffffffc008000000 T _text\n",
                         "ffffffc008000000 T _text\nffffffc008000040 V linux_banner\n",
                         "ffffffc008000000 T _text\nffffffc008000040 R linux_banner\nffffffc008000050 R linux_banner\n"):
            self.map.write_text(map_text)
            with self.assertRaises(ValueError):
                self.manifest()
        self.map.write_text("ffffffc008000000 T _text\nffffffc008000040 R linux_banner\n")
        self.version.write_text('#define UTS_VERSION "# SMP PREEMPT "\n')
        with self.assertRaises(ValueError):
            self.manifest()
