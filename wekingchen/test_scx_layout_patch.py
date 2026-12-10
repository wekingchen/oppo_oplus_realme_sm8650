import importlib.util
import tempfile
import unittest
from pathlib import Path

spec=importlib.util.spec_from_file_location("scx_layout",Path(__file__).parent/"patches/restore-scx-layout.py")
port=importlib.util.module_from_spec(spec)
spec.loader.exec_module(port)

class SCXLayoutPatchTests(unittest.TestCase):
    def fixture(self,root):
        for name,edits in port.EDITS.items():
            p=root/name
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(b"\n".join(old for old,_ in edits))

    def test_real_fields_and_zeroed_allocation(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            self.fixture(root)
            port.apply(root)
            for name,edits in port.EDITS.items():
                for _,new in edits:
                    self.assertIn(new,(root/name).read_bytes())
            self.assertIn(b"kzalloc(sizeof(struct sched_ext_entity)",(root/"kernel/sched/ext.c").read_bytes())
            with self.assertRaises(ValueError):
                port.apply(root)

    def test_fail_before_partial_writes(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            self.fixture(root)
            first=root/next(iter(port.EDITS))
            before=first.read_bytes()
            (root/"kernel/sched/ext.c").write_bytes(b"unexpected")
            with self.assertRaises(ValueError):
                port.apply(root)
            self.assertEqual(first.read_bytes(),before)
