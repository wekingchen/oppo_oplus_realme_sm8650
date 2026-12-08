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
if __name__=='__main__':
    unittest.main()
