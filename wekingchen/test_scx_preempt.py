import importlib.util
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("preempt", Path(__file__).parent/"patches/restore-scx-preempt.py")
port = importlib.util.module_from_spec(spec)
spec.loader.exec_module(port)

class PreemptTests(unittest.TestCase):
    def fixture(self, root):
        for name, edits in port.EDITS.items():
            p = root/name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"\n".join(old for old, _ in edits))

    def test_guarded_callback_and_positive_result(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.fixture(root)
            port.apply(root)
            c = (root/"kernel/sched/ext.c").read_bytes()
            hook = c.index(b"trace_android_vh_check_preempt_curr_scx(")
            for guard in (b"lockdep_assert_rq_held(rq)", b"scx_ops_enable_state() != SCX_OPS_ENABLED",
                          b"!atomic_read(&ext_module_loaded)", b"!curr->scx || !p->scx",
                          b"task_rq(p) != rq", b"cpumask_test_cpu(cpu_of(rq), p->cpus_ptr)"):
                self.assertLess(c.index(guard), hook)
            self.assertIn(b"if (check_result > 0) {", c[hook:])
            self.assertIn(b"curr->scx->slice = 0;", c[hook:])
            self.assertIn(b"resched_curr(rq);", c[hook:])
            with self.assertRaises(ValueError):
                port.apply(root)

    def test_fail_without_partial_writes(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.fixture(root)
            first = root/next(iter(port.EDITS))
            before = first.read_bytes()
            (root/"kernel/sched/ext.c").write_bytes(b"unexpected")
            with self.assertRaises(ValueError):
                port.apply(root)
            self.assertEqual(first.read_bytes(), before)
