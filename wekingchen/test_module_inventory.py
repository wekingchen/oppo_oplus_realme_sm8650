import hashlib
import tempfile
import unittest
from pathlib import Path
from audit_module_inventory import inventory, manifest

class InventoryTests(unittest.TestCase):
    def test_verified_bytes_and_conflicting_variants(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"capture"; root.mkdir()
            boot=Path(d)/"boot"; boot.mkdir()
            (root/"model.txt").write_text("PJX110")
            (root/"kernelrelease.txt").write_text("6.1.157-android14-11-o-g00d81d97d759")
            (root/"loaded-names.txt").write_text("foo_bar\nbaz\n")
            lines=[]
            for part,name,content in (("vendor_dlkm","foo-bar.ko",b"foo"),("system_dlkm","baz.ko",b"bar")):
                (root/part).mkdir()
                (root/part/name).write_bytes(content)
                lines.append(hashlib.sha256(content).hexdigest()+"  /"+part+"/lib/modules/"+name)
            (root/"device-sha256.txt").write_text("\n".join(lines))
            (boot/"foo-bar.ko").write_bytes(b"foo")
            self.assertEqual(inventory(root,boot)["inventory_gate"],"PASS")
            (boot/"foo-bar.ko").write_bytes(b"variant")
            self.assertEqual(inventory(root,boot)["same_name_distinct_bytes"],["foo_bar"])
            self.assertEqual(inventory(root,boot)["inventory_gate"],"BLOCKED")
            (root/"system_dlkm/baz.ko").write_bytes(b"bad")
            self.assertEqual(inventory(root,boot)["partition_hash_mismatches"],["system_dlkm/baz.ko"])
    def test_invalid_manifest(self):
        with self.assertRaises(ValueError): manifest("0"*64+"  /data/private.ko")
