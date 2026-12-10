import importlib.util
import tempfile
import unittest
from pathlib import Path

spec=importlib.util.spec_from_file_location("rq_init",Path(__file__).parent/"patches/restore-scx-rq-init.py")
port=importlib.util.module_from_spec(spec)
spec.loader.exec_module(port)

class RunqueueInitTests(unittest.TestCase):
    def test_zero_allocation_and_explicit_failure(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            p=root/"kernel/sched/ext.c"
            p.parent.mkdir(parents=True)
            p.write_bytes(port.OLD)
            port.apply(root)
            self.assertIn(b"kzalloc(sizeof(struct scx_rq)",p.read_bytes())
            self.assertIn(b"BUG_ON(!rq->scx);",p.read_bytes())
            self.assertNotIn(port.OLD,p.read_bytes())
            with self.assertRaises(ValueError):
                port.apply(root)

    def test_fail_without_partial_write(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            p=root/"kernel/sched/ext.c"
            p.parent.mkdir(parents=True)
            p.write_bytes(port.OLD+b"\n"+port.OLD)
            before=p.read_bytes()
            with self.assertRaises(ValueError):
                port.apply(root)
            self.assertEqual(p.read_bytes(),before)
