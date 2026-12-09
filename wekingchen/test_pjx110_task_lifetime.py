import importlib.util
import tempfile
import unittest
from pathlib import Path
ROOT=Path(__file__).parent
spec=importlib.util.spec_from_file_location("lifetime",ROOT/"patches/restore-pjx110-task-lifetime.py")
port=importlib.util.module_from_spec(spec)
spec.loader.exec_module(port)

class TaskLifetimeTests(unittest.TestCase):
    def fixture(self,root):
        for name,edits in port.EDITS.items():
            p=root/name
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_text("\n".join(old for old,_ in edits))
    def test_allocation_failure_and_final_release(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            self.fixture(root)
            port.apply(root)
            ext=(root/"kernel/sched/ext.c").read_text()
            self.assertIn("if (!p->scx)\n\t\treturn -ENOMEM;",ext)
            self.assertIn("INIT_LIST_HEAD(&p->scx->tasks_node);",ext)
            self.assertIn("task_rq_lock(p, &rf);",ext)
            self.assertIn("if (!p->scx)\n\t\treturn;",ext)
            core=(root/"kernel/sched/core.c").read_text()
            self.assertIn("ret = scx_pre_fork(p);\n\tif (ret)\n\t\treturn ret;",core)
            fork=(root/"kernel/fork.c").read_text()
            self.assertIn("tsk->scx = NULL;\n#endif\n\terr = alloc_thread_stack_node",fork)
            self.assertEqual(fork.count("kfree(tsk->scx);"),1)
            self.assertLess(fork.index("trace_android_vh_free_task(tsk);"),fork.index("kfree(tsk->scx);"))
            with self.assertRaises(ValueError): port.apply(root)
    def test_invalid_anchor_leaves_all_files_unchanged(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            self.fixture(root)
            (root/"kernel/fork.c").write_text("unexpected")
            before={name:(root/name).read_bytes() for name in port.EDITS}
            with self.assertRaises(ValueError): port.apply(root)
            self.assertEqual(before,{name:(root/name).read_bytes() for name in port.EDITS})
