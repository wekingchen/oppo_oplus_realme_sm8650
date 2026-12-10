import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).parent
spec=importlib.util.spec_from_file_location("control",ROOT/"patches/restore-pjx110-native-control.py")
port=importlib.util.module_from_spec(spec)
spec.loader.exec_module(port)

class NativeControlTests(unittest.TestCase):
    def test_source_and_control_contract(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d)
            p=d/"kernel/sched/ext.c"
            p.parent.mkdir(parents=True)
            p.write_text("\n".join(old for old,_ in port.EDITS))
            port.apply(d)
            self.assertIn("if (IS_ERR(helper))",p.read_text())
            self.assertIn("ret = -ECANCELED;",p.read_text())
            h=(d/"kernel/sched/pjx110-native-control.h").read_text()
            self.assertIn('proc_create("pjx110_native_enable",0600',h)
            self.assertIn("ns_capable(&init_user_ns,CAP_SYS_ADMIN)",h)
            self.assertIn("!pjx110_requested || !pjx110_topology_ok",h)
            self.assertIn("!pjx110_vendor_ready()",h)
            self.assertIn("scx_ops_enable(&ops)",h)
            self.assertIn("kthread_flush_work(&scx_ops_disable_work)",h)
            self.assertIn("!pjx110_queues_empty()",h)
            self.assertIn('proc_create("scx_enable",0600',h)
            self.assertIn("pjx110_native_set(value!=0)",h)
            with self.assertRaises(ValueError):
                port.apply(d)
    def test_no_partial_write_on_missing_anchor(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d)
            p=d/"kernel/sched/ext.c"
            p.parent.mkdir(parents=True)
            p.write_text("\n".join(old for old,_ in port.EDITS[:-1]))
            before=p.read_bytes()
            with self.assertRaises(ValueError):
                port.apply(d)
            self.assertEqual(p.read_bytes(),before)
            self.assertFalse((d/"kernel/sched/pjx110-native-control.h").exists())
    def test_runtime_owner_and_migration_guard(self):
        h=(ROOT/"runtime/pjx110-native-runtime.h").read_text()
        self.assertIn("READ_ONCE(pjx110_owner)==PJX_OWNER_NATIVE",h)
        self.assertIn("is_migration_disabled(p) ? task_cpu(p)",h)
        self.assertIn("i!=cpu && READ_ONCE(per_cpu(pjx110_pcp,i).nr)",h)

    def test_error_publication_and_worker_claim_are_serialized(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"kernel/sched/ext.c"
            p.parent.mkdir(parents=True)
            p.write_text("\n".join(old for old,_ in port.EDITS))
            port.apply(Path(d))
            h=p.read_text()
            self.assertEqual(h.count("DEFINE_RAW_SPINLOCK(pjx110_exit_lock)"),1)
            worker=h.split("int i, cpu, type;",1)[1].split("cancel_delayed_work_sync",1)[0]
            self.assertLess(worker.index("raw_spin_lock_irqsave"),worker.index("atomic_read(&scx_exit_type)"))
            self.assertLess(worker.index("atomic_try_cmpxchg"),worker.rindex("raw_spin_unlock_irqrestore"))
            self.assertIn("raw_spin_unlock_irqrestore(&pjx110_exit_lock, exit_flags);\n\t\t\treturn;",worker)
            error=h.split("va_list args;",1)[1].split("pjx110_md_record_error(26);",1)[0]
            self.assertLess(error.index("raw_spin_lock_irqsave"),error.index("atomic_try_cmpxchg"))
            self.assertIn("raw_spin_unlock_irqrestore(&pjx110_exit_lock, exit_flags);\n\t\treturn;",error)
            self.assertIn("va_end(args);\n\traw_spin_unlock_irqrestore(&pjx110_exit_lock, exit_flags);\n\n\tirq_work_queue",h)
            self.assertIn("raw_spin_lock_irqsave(&pjx110_exit_lock, exit_flags);\n\tmemset(&scx_exit_info, 0, sizeof(scx_exit_info));\n\tatomic_set(&scx_exit_type, SCX_EXIT_NONE);\n\traw_spin_unlock_irqrestore",h)
