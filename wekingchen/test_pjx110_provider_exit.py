import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).parent
spec=importlib.util.spec_from_file_location("provider",ROOT/"patches/restore-pjx110-provider-exit.py")
port=importlib.util.module_from_spec(spec)
spec.loader.exec_module(port)

class ProviderExitTests(unittest.TestCase):
    def test_watchdog_tick_and_atomic_patch(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"kernel/sched/ext.c"
            p.parent.mkdir(parents=True)
            p.write_text("\n".join(old for old,_ in port.EDITS))
            port.apply(Path(d))
            s=p.read_text()
            self.assertEqual(s.count("if (pjx110_provider_failed())"),2)
            self.assertIn("curr->scx->slice = 0;\n\t\tresched_curr(rq);",s)
            before=p.read_bytes()
            with self.assertRaises(ValueError):
                port.apply(Path(d))
            self.assertEqual(p.read_bytes(),before)
    def test_native_only_async_error_and_control(self):
        h=(ROOT/"runtime/pjx110-native-runtime.h").read_text()
        fn=h.split("static bool pjx110_provider_failed(void)",1)[1].split("static bool pjx110_active",1)[0]
        self.assertIn("READ_ONCE(pjx110_owner)!=PJX_OWNER_NATIVE",fn)
        self.assertIn("scx_ops_enable_state()!=SCX_OPS_ENABLED",fn)
        self.assertIn("pjx110_vendor_ready()",fn)
        self.assertIn("scx_ops_error(",fn)
        self.assertNotIn("kthread_flush_work",fn)
        ctl=(ROOT/"runtime/pjx110-native-control.h").read_text()
        enable=ctl.split("    if (enable) {",1)[1].split("    } else if",1)[0]
        self.assertLess(enable.index("!pjx110_vendor_ready()"),enable.index("if (pjx110_active()) goto out;"))

    def test_provider_recheck_after_permission_and_enable(self):
        h=(ROOT/"runtime/pjx110-native-runtime.h").read_text()
        consume=h.split("static bool pjx110_consume(",1)[1].split("/* Page-backed",1)[0]
        callbacks=consume.index("trace_android_vh_scx_consume_dsq_allowed(rq,rf,1,&nonperiod);")
        recheck=consume.index("if (!pjx110_active())",callbacks)
        self.assertLess(recheck,consume.index("if (period==1"))
        self.assertIn("goto drain;",consume[recheck:])
        drain=consume.split("drain:",1)[1]
        self.assertLess(drain.index("pjx110_provider_failed();"),drain.index("pjx110_range("))
        self.assertIn("consume_dispatch_q(rq,rf,&per_cpu(pjx110_pcp,i))",drain)
        ctl=(ROOT/"runtime/pjx110-native-control.h").read_text()
        enable=ctl.split("ret=scx_ops_enable(&ops);",1)[1].split("} else if (READ_ONCE(pjx110_owner)",1)[0]
        self.assertIn("else if (!pjx110_vendor_ready())",enable)
        self.assertIn("pjx110_provider_failed();",enable)
        self.assertIn("ret=-EAGAIN;",enable)
        read=ctl.split("static ssize_t pjx110_native_read(",1)[1].split("static ssize_t pjx110_native_write(",1)[0]
        self.assertIn("if (pjx110_active())",read)

    def test_misfit_preference_is_bounded_by_task_age(self):
        h=(ROOT/"runtime/pjx110-native-runtime.h").read_text()
        misfit=h.split("static bool pjx110_misfit(",1)[1].split("static bool pjx110_expired(",1)[0]
        self.assertLess(misfit.index("!pjx110_misfit_index(i)"),misfit.index("pjx110_deadline_ms[i]"))
        self.assertIn("time_after_eq(jiffies,(unsigned long)p->scx->runnable_at+",misfit)
        self.assertIn("msecs_to_jiffies(pjx110_deadline_ms[i])))\n        return false;",misfit)
        self.assertIn("for_each_cpu_and(cpu,p->cpus_ptr,cpu_active_mask)",misfit)
        self.assertIn("!is_migration_disabled(p)",misfit)

    def test_latched_exit_closes_native_routing_and_enable(self):
        h=(ROOT/"runtime/pjx110-native-runtime.h").read_text()
        fn=h.split("static bool pjx110_active(void)",1)[1].split("static void",1)[0]
        self.assertIn("atomic_read(&scx_exit_type)==SCX_EXIT_NONE",fn)
        ctl=(ROOT/"runtime/pjx110-native-control.h").read_text()
        enable=ctl.split("    if (enable) {",1)[1].split("} else if (READ_ONCE(pjx110_owner)",1)[0]
        self.assertIn("if (pjx110_active()) goto out;",enable)
        self.assertIn("else if (!pjx110_active())",enable)
        self.assertIn("ret=-EAGAIN;",enable.split("else if (!pjx110_active())",1)[1])
