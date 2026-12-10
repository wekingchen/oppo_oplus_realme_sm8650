import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from audit_module_set import audit
from audit_module_inventory import manifest

class FullModuleScopeTests(unittest.TestCase):
    def test_nested_manifest(self):
        h="a"*64
        m=manifest(h+"  /system_dlkm/lib/modules/6.1.157/kernel/mm/zsmalloc.ko\n"+h+"  /vendor_dlkm/lib/modules/a.ko")
        self.assertEqual(len(m),2)
        self.assertIn("system_dlkm/6.1.157/kernel/mm/zsmalloc.ko",m)
        with self.assertRaises(ValueError):
            manifest(h+"  /system_dlkm/lib/modules/../a.ko\n"+h+"  /vendor_dlkm/lib/modules/a.ko")
    def test_active_provider_not_inferred_from_crc(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            for name in ["stock","vendor","client"]:
                (root/(name+".ko")).write_bytes(name.encode())
            s=root/"symvers"; s.write_text("0x01 core vmlinux EXPORT_SYMBOL\n")
            def fake(p):
                return ({"shared":2,"core":1},{}) if p.stem=="client" else ({},{"shared":2})
            with patch("audit_module_set.elf",side_effect=fake):
                self.assertEqual(audit(root,s)["module_crc_gate"],"BLOCKED")
                r=audit(root,s,["client","vendor"])
                self.assertEqual(r["module_crc_gate"],"PASS")
                self.assertEqual(r["counts"],{"kernel_match":1,"module_match":1})
                self.assertFalse(r["flash_allowed"])
                with self.assertRaises(ValueError): audit(root,s,["missing"])
                d=root/"copy";d.mkdir()
                (d/"vendor.ko").write_bytes(b"vendor")
                self.assertEqual(audit(root,s,["client","vendor"])["module_count"],2)
                (d/"vendor.ko").write_bytes(b"different")
                with self.assertRaises(ValueError): audit(root,s,["client","vendor"])
