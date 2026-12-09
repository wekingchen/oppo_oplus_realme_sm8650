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
        self.assertLess(enable.index("!pjx110_vendor_ready()"),enable.index("SCX_OPS_ENABLED) goto out;"))
