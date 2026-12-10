import importlib.util
import tempfile
import unittest
from pathlib import Path

spec=importlib.util.spec_from_file_location("scx_prop",Path(__file__).parent/"patches/restore-scx-property.py")
port=importlib.util.module_from_spec(spec)
spec.loader.exec_module(port)

class PropertyTests(unittest.TestCase):
    def fixture(self,root):
        for name,edits in port.EDITS.items():
            p=root/name
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(b"\n".join(old for old,_ in edits))

    def test_property_storage_and_null_read(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            self.fixture(root)
            port.apply(root)
            hdr=(root/"include/linux/sched.h").read_bytes()
            self.assertIn(b"ANDROID_KABI_RESERVE(4)",hdr)
            self.assertIn(b"return scx ? READ_ONCE(scx->sched_prop) : 0;",hdr)
            self.assertNotIn(b"p->sched_prop",hdr)
            c=(root/"kernel/sched/ext.c").read_bytes()
            self.assertIn(b"p->scx->sched_prop = 0;",c)
            self.assertIn(b"p->scx->top_task_prop = 0;",c)
            with self.assertRaises(ValueError):
                port.apply(root)

    def test_atomic_failure(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            self.fixture(root)
            first=root/"include/linux/sched.h"
            before=first.read_bytes()
            (root/"kernel/sched/debug.c").write_bytes(b"unexpected")
            with self.assertRaises(ValueError):
                port.apply(root)
            self.assertEqual(first.read_bytes(),before)
