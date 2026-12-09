import copy
import tempfile
import unittest
from pathlib import Path
from tools.temporary_boot_identity import RELEASE, identity, verify_trial

HOST = "ace3pro-0123456789ab-12345-1"
VERSION = "Linux version " + RELEASE + " (ace3pro@" + HOST + ") (clang version 20) #1 SMP"
STOCK = "Linux version " + RELEASE + " (stock@builder) (clang version 20) #1 SMP"
def snapshot(version):
    return {"boot_completed":"1", "slot":"_a", "firmware":"PJX110_16.0.5.1301(CN01)",
            "release": RELEASE, "proc_version":version}

class TemporaryBootIdentityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.image = Path(self.tmp.name)/"Image"
        self.raw = bytes(56)+b"ARMd"+bytes(4)+VERSION.encode()+b"\n\0"
        self.image.write_bytes(self.raw)

    def test_identity_and_roundtrip(self):
        meta = identity(self.image,HOST)
        self.assertEqual(meta["proc_version"], VERSION)
        self.assertFalse(meta["temporary_boot_allowed"])
        self.assertFalse(meta["flash_allowed"])
        result = verify_trial(meta,snapshot(STOCK),snapshot(VERSION),snapshot(STOCK))
        self.assertEqual(result["identity_gate"],"PASS")
        self.assertFalse(result["flash_allowed"])

    def test_wrong_image_or_missing_banner(self):
        for data in (b"ANDROID!"+self.raw, self.raw[:64],
                     self.raw.replace(HOST.encode(),b"wrong"),
                     self.raw+VERSION.replace("#1","#2").encode()+b"\n\0"):
            with self.subTest(data=data[:20]):
                self.image.write_bytes(data)
                with self.assertRaises(ValueError):
                    identity(self.image,HOST)

    def test_false_okay_and_restore_failure(self):
        meta=identity(self.image,HOST)
        for baseline,trial,restored in ((STOCK,STOCK,STOCK),(VERSION,VERSION,STOCK),
                                        (STOCK,VERSION,VERSION)):
            with self.assertRaises(ValueError):
                verify_trial(meta,snapshot(baseline),snapshot(trial),snapshot(restored))

    def test_changed_slot_firmware_or_incomplete_boot(self):
        meta=identity(self.image,HOST)
        for key,value in (("slot","_b"),("firmware","PJX110_16.0.5.701(CN01)"),
                          ("boot_completed","0"),("release","6.1.158")):
            trial=snapshot(VERSION)
            trial[key]=value
            with self.assertRaises(ValueError):
                verify_trial(meta,snapshot(STOCK),trial,snapshot(STOCK))

    def test_invalid_metadata(self):
        meta=identity(self.image,HOST)
        for key,value in (("build_host","wrong"),("image_sha256","bad"),
                          ("proc_version",STOCK),("schema",2)):
            invalid=copy.deepcopy(meta)
            invalid[key]=value
            with self.assertRaises(ValueError):
                verify_trial(invalid,snapshot(STOCK),snapshot(VERSION),snapshot(STOCK))
