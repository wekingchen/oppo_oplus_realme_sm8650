import importlib.util
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("load_proc", Path(__file__).parent/"patches/restore-scx-load-proc.py")
port = importlib.util.module_from_spec(spec)
spec.loader.exec_module(port)

class LoadProcTests(unittest.TestCase):
    def fixture(self, root):
        for name, edits in port.EDITS.items():
            p = root/name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"\n".join(old for old,_ in edits))

    def test_real_proc_owner_and_load_events(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            self.fixture(root)
            port.apply(root)
            c=(root/"kernel/sched/ext.c").read_bytes()
            self.assertIn(b'proc_mkdir("hmbird_sched", NULL)',c)
            self.assertIn(b"subsys_initcall(hmbird_vendor_proc_init)",c)
            self.assertIn(b"EXPORT_SYMBOL_GPL(hmbird_dir)",c)
            self.assertEqual(c.count(b"trace_android_vh_hmbird_update_load("),4)
            for name,value in [(b"PUT_PREV_TASK",0),(b"PICK_NEXT_TASK",1),(b"TASK_UPDATE",4)]:
                self.assertIn(b"HMBIRD_"+name+b" = "+str(value).encode(),c)
            with self.assertRaises(ValueError):
                port.apply(root)

    def test_missing_anchor_does_not_write(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            self.fixture(root)
            first=root/next(iter(port.EDITS))
            before=first.read_bytes()
            (root/"kernel/sched/ext.c").write_bytes(b"unexpected source")
            with self.assertRaises(ValueError):
                port.apply(root)
            self.assertEqual(first.read_bytes(),before)
