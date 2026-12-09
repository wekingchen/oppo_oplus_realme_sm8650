import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).parent
spec=importlib.util.spec_from_file_location("idle",ROOT/"patches/restore-pjx110-idle-policy.py")
port=importlib.util.module_from_spec(spec)
spec.loader.exec_module(port)

class IdlePolicyTests(unittest.TestCase):
    def test_actual_select_patch_and_reapplication(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"kernel/sched/ext.c"
            p.parent.mkdir(parents=True)
            p.write_text("\n".join(old for old,_ in port.EDITS))
            port.apply(Path(t))
            s=p.read_text()
            self.assertIn("pjx110_idle_candidates(p, &native_allowed)",s)
            self.assertIn("scx_pick_idle_cpu(idle_allowed)",s)
            self.assertEqual(s.count("cpumask_test_cpu(cpu, idle_allowed)"),2)
            before=p.read_bytes()
            with self.assertRaises(ValueError): port.apply(Path(t))
            self.assertEqual(before,p.read_bytes())

    def test_compiled_idle_eligibility(self):
        code=r'''
#include <assert.h>
#include "pjx110-native-policy.h"
int main(void) {
    unsigned int rescue=PJX110_LOAD_VALID|PJX110_LOAD_RESCUE;
    assert(pjx110_idle_candidate(0,0) && pjx110_idle_candidate(0,1));
    assert(!pjx110_idle_candidate(0,2) && !pjx110_idle_candidate(0,4));
    assert(pjx110_idle_candidate(rescue,2));
    assert(!pjx110_idle_candidate(rescue,4));
    assert(pjx110_idle_candidate(rescue|PJX110_LOAD_ISOLATE,4));
    assert(!pjx110_idle_candidate(rescue|PJX110_LOAD_ISOLATE,3));
    assert(!pjx110_idle_candidate(rescue|PJX110_LOAD_ISOLATE,5));
    assert(!pjx110_idle_candidate(PJX110_LOAD_ISOLATE,4));
    /* All 32 state-bit combinations across all six CPU classes.
     * Unknown class never receives normal global work. */
    for (unsigned int load=0;load<32;load++) {
        assert(pjx110_global_mode(load,0)==PJX_DISPATCH_NORMAL);
        assert(pjx110_global_mode(load,1)==PJX_DISPATCH_NORMAL);
        assert(pjx110_global_mode(load,3)==PJX_DISPATCH_NONE);
        assert(pjx110_global_mode(load,5)==PJX_DISPATCH_NONE);
        assert(pjx110_global_mode(load,2)==(pjx110_idle_candidate(load,2)?
               PJX_DISPATCH_NORMAL:PJX_DISPATCH_OVERDUE));
        assert(pjx110_global_mode(load,4)==(pjx110_idle_candidate(load,4)?
               PJX_DISPATCH_NORMAL:PJX_DISPATCH_OVERDUE));
    }
    unsigned int little=rescue|PJX110_LOAD_LITTLE;
    assert(pjx110_prefer_little(0,0));
    assert(!pjx110_prefer_little(little,1));
    assert(pjx110_prefer_little(little,2));
    assert(!pjx110_prefer_little(little,4));
    assert(pjx110_prefer_little(little|PJX110_LOAD_ISOLATE,4));
    assert(!pjx110_prefer_little(little|PJX110_LOAD_BIG,2));
    assert(!pjx110_prefer_little(rescue|PJX110_LOAD_BIG,2));
    assert(!pjx110_prefer_little(PJX110_LOAD_LITTLE,2));
    assert(!pjx110_prefer_little(little,3));
    assert(pjx110_global_mode(31,99)==PJX_DISPATCH_NONE);
    return 0;
}'''
        with tempfile.TemporaryDirectory() as t:
            out=Path(t)/"idle"
            subprocess.run([os.environ.get("CC","cc"),"-std=gnu11","-Wall","-Wextra","-Werror",
                "-I",str(ROOT/"runtime"),"-x","c","-","-o",str(out)],input=code,text=True,check=True)
            subprocess.run([str(out)],check=True)

    def test_proc_gate_and_effective_mask(self):
        ctl=(ROOT/"runtime/pjx110-native-control.h").read_text()
        self.assertIn("len>4",ctl)
        self.assertIn("kstrtoint(strstrip(input),0,&value)",ctl)
        self.assertIn("ns_capable(&init_user_ns,CAP_SYS_ADMIN)",ctl)
        self.assertIn('proc_create("scx_enable",0600',ctl)
        self.assertIn("proc_remove(diag)",ctl)
        h=(ROOT/"runtime/pjx110-native-runtime.h").read_text()
        section=h.split("static void pjx110_idle_candidates",1)[1].split("static bool pjx110_misfit",1)[0]
        self.assertIn("cpu_active_mask",section)
        self.assertIn("is_migration_disabled(p)",section)
        self.assertNotIn("cpumask_clear_cpu(cpu,iso_masks",section)

    def test_reserve_dispatch_paths(self):
        h=(ROOT/"runtime/pjx110-native-runtime.h").read_text()
        fn=h.split("static bool pjx110_consume(",1)[1].split("/* Page-backed",1)[0]
        self.assertIn("mode=pjx110_global_mode(load,cls);",fn)
        self.assertLess(fn.index("trace_android_vh_scx_consume_dsq_allowed(rq,rf,1,&nonperiod);"),fn.index("cls=pjx110_cpu_class(cpu);"))
        self.assertLess(fn.index("mode=pjx110_global_mode(load,cls);"),fn.index("if (!pjx110_active())",fn.index("mode=pjx110_global_mode(load,cls);")))
        closed=fn.split("if (mode==PJX_DISPATCH_OVERDUE)",1)[1].split("if (mode==PJX_DISPATCH_NORMAL)",1)[0]
        self.assertIn("if (period==1 && pjx110_range_expired",closed)
        self.assertIn("if (nonperiod==1 && pjx110_range_expired",closed)
        self.assertNotIn("pjx110_nonperiod(",closed)
        normal=fn.split("if (mode==PJX_DISPATCH_NORMAL)",1)[1].split("drain:",1)[0]
        self.assertIn("pjx110_prefer_little(load,cls)",normal)
        self.assertIn("if (mode!=PJX_DISPATCH_NORMAL) return false;",normal)
        drain=fn.split("drain:",1)[1]
        self.assertIn("pjx110_range(rq,rf,0,PJX110_GLOBAL_COUNT)",drain)
        self.assertIn("if (READ_ONCE(pcp->nr) && consume_dispatch_q(rq,rf,pcp)) return true;",fn)
