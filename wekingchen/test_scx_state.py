import importlib.util
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("scx_state", Path(__file__).parent / "patches/restore-scx-state.py")
port = importlib.util.module_from_spec(spec)
spec.loader.exec_module(port)

class SCXStateTests(unittest.TestCase):
    def fixture(self, root):
        for name, edits in port.EDITS.items():
            p = root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"\n".join(old for old, _ in edits))

    def test_state_ownership_and_transitions(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            self.fixture(root)
            port.apply(root)
            c = (root/"kernel/sched/ext.c").read_bytes()
            h = (root/"kernel/sched/ext.h").read_bytes()
            self.assertIn(b"DEFINE_STATIC_KEY_FALSE(scx_internal_ops_key)", c)
            self.assertNotIn(b"static_branch_enable_cpuslocked(&__scx_ops_enabled)", c)
            self.assertIn(b"static_branch_unlikely(&scx_internal_ops_key)", h)
            for n in (b"__scx_ops_enabled", b"non_ext_task", b"ext_module_loaded"):
                self.assertIn(b"EXPORT_SYMBOL_GPL("+n+b")",c)
            self.assertIn(b"if (atomic_read(&ext_module_loaded))", c)
            self.assertIn(b"atomic_set(&__scx_ops_enabled, 1)", c)
            self.assertIn(b"atomic_set(&__scx_ops_enabled, 0)", c)
            self.assertIn(b"trace_android_vh_hmbird_update_load_enable(true)",c)
            self.assertIn(b"trace_android_vh_hmbird_update_load_enable(false)",c)
            with self.assertRaises(ValueError):
                port.apply(root)

    def test_atomic_rejection(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            self.fixture(root)
            first=root/next(iter(port.EDITS))
            before=first.read_bytes()
            (root/"kernel/sched/ext.c").write_bytes(b"unexpected source")
            with self.assertRaises(ValueError):
                port.apply(root)
            self.assertEqual(first.read_bytes(),before)
