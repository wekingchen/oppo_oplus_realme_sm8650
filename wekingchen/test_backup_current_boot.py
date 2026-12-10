import copy
import hashlib
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from tools import backup_current_boot as b

BASE = {"model":"PJX110","boot_completed":"1","slot":"_a","release":b.RELEASE,
        "proc_version":"Linux version "+b.RELEASE+" (stock@builder) #1 SMP",
        "firmware":{"ro.build.version.ota":"PJX110_16.0.5.1301(CN01)"},
        "device_state":"unlocked"}
DATA=b"ANDROID!"+bytes(120)
SHA=hashlib.sha256(DATA).hexdigest()

class FakeADB:
    def __init__(self):
        self.s=copy.deepcopy(BASE)
        self.copies=0
        self.hashes=[SHA,SHA]
        self.changed=False
        self.data=DATA
        self.size=len(DATA)
        self.uid="uid=0(root) gid=0(root)"
    def identity(self):
        ret=copy.deepcopy(self.s)
        if self.changed and self.copies:
            ret["slot"]="_b"
        return ret
    def shell(self,cmd,root=False):
        assert cmd=="id" and root
        return self.uid
    def block_hash(self,block):
        assert block=="/dev/block/by-name/boot_a"
        return self.hashes.pop(0)
    def block_size(self,block):
        return self.size
    def copy(self,block,path):
        self.copies+=1
        path.write_bytes(self.data)

class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out=Path(self.tmp.name)/"backup"
        mock=patch.object(b,"BOOT_SIZE",len(DATA))
        mock.start()
        self.addCleanup(mock.stop)

    def test_exact_single_authorized_device(self):
        self.assertEqual(b.one_device("List of devices attached\nserial\tdevice\n"),"serial")
        for s in ("List of devices attached\n",
                  "List of devices attached\nserial\tunauthorized\n",
                  "List of devices attached\na\tdevice\nb\tdevice\n"):
            with self.assertRaises(ValueError):
                b.one_device(s)

    def test_success_and_no_overwrite(self):
        f=FakeADB()
        r=b.capture(f,self.out)
        self.assertEqual(r["image_sha256"],SHA)
        self.assertFalse(r["temporary_boot_allowed"])
        self.assertFalse(r["flash_allowed"])
        self.assertEqual((self.out/r["image"]).read_bytes(),DATA)
        with self.assertRaises(FileExistsError):
            b.capture(FakeADB(),self.out)
        self.assertEqual((self.out/r["image"]).read_bytes(),DATA)

    def test_wrong_device_firmware_slot_or_candidate_stops_before_copy(self):
        for k,v in (("model","other"),("boot_completed","0"),("slot","_c"),
                    ("release","other"),("firmware",{"ota":"16.0.5.13010"}),
                    ("proc_version","Linux version "+b.RELEASE+" (ace3pro@ace3pro-id) #1 SMP")):
            f=FakeADB()
            f.s[k]=v
            with self.assertRaises(ValueError):
                b.capture(f,self.out)
            self.assertEqual(f.copies,0)
            self.assertFalse(self.out.exists())

    def test_missing_root_wrong_size_or_stock_hash(self):
        for key,val in (("uid","uid=2000(shell)"),("size",0),("hashes",[b.STOCK_SHA])):
            f=FakeADB()
            setattr(f,key,val)
            with self.assertRaises(ValueError):
                b.capture(f,self.out)
            self.assertEqual(f.copies,0)

    def test_corrupt_copy_changed_slot_and_changed_device_hash(self):
        for key,val in (("data",DATA[:-1]),("data",DATA[:-1]+b"x"),
                        ("changed",True),("hashes",[SHA,"f"*64])):
            f=FakeADB()
            setattr(f,key,val)
            with self.assertRaises(ValueError):
                b.capture(f,self.out)
            self.assertFalse(self.out.exists())
            self.assertEqual(list(Path(self.tmp.name).iterdir()),[])

    def test_adb_binary_transfer_uses_read_only_block_and_local_file(self):
        with patch.object(b.ADB,"_text",return_value="List of devices attached\none\tdevice"):
            adb=b.ADB("adb.exe")
        dest=Path(self.tmp.name)/"capture.img"
        with patch.object(b.subprocess,"run") as run:
            adb.copy("/dev/block/by-name/boot_a",dest)
        args,kw=run.call_args
        self.assertEqual(args[0][:4],["adb.exe","-s","one","exec-out"])
        self.assertIn("dd if=/dev/block/by-name/boot_a",args[0][4])
        self.assertNotIn(" of=",args[0][4])
        self.assertTrue(kw["check"])
        self.assertEqual(kw["timeout"],300)

    def test_verify_existing_never_copies_or_modifies_local_file(self):
        image=Path(self.tmp.name)/"existing.img"
        image.write_bytes(DATA)
        f=FakeADB()
        r=b.verify_existing(f,image)
        self.assertEqual(r["status"],"VERIFIED_EXISTING_BACKUP")
        self.assertEqual(r["image_sha256"],SHA)
        self.assertEqual(f.copies,0)
        self.assertEqual(image.read_bytes(),DATA)
        self.assertEqual(list(Path(self.tmp.name).iterdir()),[image])

    def test_verify_existing_rejects_stale_hash_and_changed_partition(self):
        image=Path(self.tmp.name)/"existing.img"
        image.write_bytes(DATA)
        for hashes in (["f"*64], [SHA,"f"*64], [b.STOCK_SHA]):
            f=FakeADB()
            f.hashes=hashes
            with self.assertRaises(ValueError):
                b.verify_existing(f,image)
            self.assertEqual(f.copies,0)
        image.write_bytes(DATA[:-1])
        with self.assertRaises(ValueError):
            b.verify_existing(FakeADB(),image)
        self.assertEqual(image.read_bytes(),DATA[:-1])
