import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
root=Path(__file__).parent
spec=importlib.util.spec_from_file_location("walt",root/"patches/restore-pjx110-walt.py")
port=importlib.util.module_from_spec(spec)
spec.loader.exec_module(port)

class WaltTests(unittest.TestCase):
    def test_tick_and_disable_paths(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"kernel/sched/ext.c"
            p.parent.mkdir(parents=True)
            p.write_text("\n".join(old for old,_ in port.EDITS))
            port.apply(Path(t))
            self.assertIn("pjx110_sample_load();",p.read_text())
            self.assertIn("pjx110_reset_load();",p.read_text())
            before=p.read_bytes()
            with self.assertRaises(ValueError):
                port.apply(Path(t))
            self.assertEqual(p.read_bytes(),before)

    def test_compiled_stock_thresholds(self):
        c=r'''
#include <assert.h>
#include "pjx110-native-policy.h"
int main(void) {
    unsigned int s=0;
    unsigned long long p=999;
    assert(!pjx110_percent(100,0,&p) && p==999);
    assert(!pjx110_percent(~0ULL,1024,&p));
    assert(pjx110_percent(512,1024,&p) && p==50);
    assert(pjx110_percent(0,1024,&p) && p==0);
    assert(pjx110_percent(1024,512,&p) && p==200);
    s=pjx110_load_step(s,1,65,55,75);
    assert(s==PJX110_LOAD_VALID);
    s=pjx110_load_step(s,1,66,55,76);
    assert(s==(PJX110_LOAD_VALID|PJX110_LOAD_RESCUE|PJX110_LOAD_LITTLE|PJX110_LOAD_ISOLATE));
    s=pjx110_load_step(s,1,50,40,60);
    assert(s & PJX110_LOAD_RESCUE);
    assert(s & PJX110_LOAD_ISOLATE);
    assert(s & PJX110_LOAD_LITTLE);
    s=pjx110_load_step(s,1,50,56,59);
    assert(s & PJX110_LOAD_BIG);
    assert(!(s & PJX110_LOAD_LITTLE));
    assert(!(s & PJX110_LOAD_ISOLATE));
    s=pjx110_load_step(s,1,49,39,99);
    assert(s==PJX110_LOAD_VALID);
    assert(!pjx110_load_step(31,0,100,100,100));
    return 0;
}'''
        with tempfile.TemporaryDirectory() as t:
            out=Path(t)/"walt"
            subprocess.run([os.environ.get("CC","cc"),"-std=gnu11","-Wall","-Wextra","-Werror",
                "-I",str(root/"runtime"),"-x","c","-","-o",str(out)],input=c,text=True,check=True)
            subprocess.run([str(out)],check=True)

    def test_real_provider_checks_and_no_mask_writes(self):
        h=(root/"runtime/pjx110-native-runtime.h").read_text()
        self.assertIn("trace_android_vh_get_util_enabled()",h)
        self.assertIn("trace_android_vh_scx_cpu_exclusive_enabled()",h)
        self.assertIn("trace_android_vh_scx_consume_dsq_allowed_enabled()",h)
        self.assertIn("raw_spin_trylock_irqsave(&pjx110_load_lock",h)
        self.assertIn("arch_scale_cpu_capacity(cpu)",h)
        self.assertIn("pjx110_load_jiffy==now",h)
        sample=h.split("static void pjx110_sample_load(void)",1)[1].split("static void pjx110_reset_load",1)[0]
        self.assertNotIn("cpumask_set_cpu",sample)
