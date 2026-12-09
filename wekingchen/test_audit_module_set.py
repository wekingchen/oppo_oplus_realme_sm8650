import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from audit_module_set import audit, elf

class ModuleSetTests(unittest.TestCase):
    def test_provider_resolution(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)
            for f in ('a.ko','b.ko'):
                (p/f).touch()
            (p/'symvers').write_text('0x01 core vmlinux EXPORT_SYMBOL\n')
            def fake(path):
                return ({'core':1,'peer':2,'unknown':3,'bad':4},{}) if path.name=='a.ko' else ({},{'peer':2,'bad':5})
            with patch('audit_module_set.elf',side_effect=fake):
                r=audit(p,p/'symvers')
            self.assertEqual(r['counts'], {'kernel_match':1,'module_match':1,'unresolved':1,'module_conflict':1})
            self.assertFalse(r['flash_allowed'])
    def test_bad_elf(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/'bad.ko'
            p.write_bytes(b'not ELF')
            with self.assertRaises(ValueError):
                elf(p)
    def test_unused_provider_collision_fails(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)
            (p/"a.ko").touch()
            (p/"b.ko").touch()
            (p/"symvers").write_text("0x01 core vmlinux EXPORT_SYMBOL\n")
            def fake(path):
                return ({},{"unused":2,"core":1}) if path.name=="a.ko" else ({},{"unused":2})
            with patch("audit_module_set.elf",side_effect=fake):
                r=audit(p,p/"symvers")
            self.assertEqual(r["issues"],[])
            self.assertEqual(r["module_crc_gate"],"BLOCKED")
            self.assertEqual({x["symbol"] for x in r["provider_collisions"]},{"core","unused"})
            self.assertFalse(r["flash_allowed"])
    def test_duplicate_kernel_export_fails(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)
            (p/"a.ko").touch()
            (p/"symvers").write_text("0x01 core vmlinux EXPORT_SYMBOL\n"*2)
            with self.assertRaises(ValueError):
                audit(p,p/"symvers")
if __name__=='__main__':
    unittest.main()
