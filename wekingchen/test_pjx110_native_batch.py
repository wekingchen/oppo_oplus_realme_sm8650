import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

root=Path(__file__).parent
spec=importlib.util.spec_from_file_location("native",root/"patches/restore-pjx110-native-batch.py")
port=importlib.util.module_from_spec(spec)
spec.loader.exec_module(port)

class NativeBatchTests(unittest.TestCase):
    def fixture(self,d):
        for name,edits in port.EDITS.items():
            p=d/name
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_text("\n".join(old for i,(old,_) in enumerate(edits)
                         for _ in range(port.MULTIPLE.get((name,i),1))))
    def test_install_actual_paths(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d)
            self.fixture(d)
            port.apply(d)
            c=(d/"kernel/sched/ext.c").read_text()
            self.assertIn('dispatch_enqueue(pjx110_task_dsq(p), p, enq_flags);',c)
            self.assertEqual(c.count("|| pjx110_consume(rq, rf)"),2)
            self.assertEqual(c.count("if (pjx110_misfit(rq, p, dsq))"),2)
            self.assertIn("pjx110_init_md();",c)
            h=(d/"kernel/sched/pjx110-native-runtime.h").read_text()
            self.assertIn("get_zeroed_page(GFP_KERNEL)",h)
            self.assertIn("raw_spin_trylock_irqsave(&dsq->lock,qflags)",h)
            self.assertIn("!SCX_HAS_OP(enqueue) && !SCX_HAS_OP(dispatch)",h)
            self.assertIn("trace_android_vh_scx_consume_dsq_allowed(rq,rf,0,&period)",h)
            self.assertIn("trace_android_vh_scx_consume_dsq_allowed(rq,rf,1,&nonperiod)",h)
            with self.assertRaises(ValueError):
                port.apply(d)
    def test_fail_before_writing(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d)
            self.fixture(d)
            p=d/"kernel/sched/ext.c"
            p.write_text("unexpected")
            first=d/next(iter(port.EDITS))
            before=first.read_bytes()
            with self.assertRaises(ValueError):port.apply(d)
            self.assertEqual(first.read_bytes(),before)
            self.assertFalse((d/"kernel/sched/pjx110-native-runtime.h").exists())
    def test_stock_values_and_classification(self):
        c=r'''
#include <assert.h>
#include "pjx110-native-policy.h"
#include "pjx110-minidump-record.h"
int main(void){
    struct md_info_t md;
    assert((PJX110_MASK_EX_FREE|PJX110_MASK_PARTIAL|PJX110_MASK_BIG|PJX110_MASK_LITTLE)==255);
    assert(PJX110_MASK_EXCLUSIVE==0);
    assert(pjx110_group_index("display")==5 && pjx110_group_index("multimedia")==5);
    assert(pjx110_group_index("top-app")==6 && pjx110_group_index("foreground")==7);
    assert(pjx110_group_index("background")==9 && pjx110_group_index("unknown")==8);
    assert(pjx110_task_index(49,2,1,9,0,0)==0);
    assert(pjx110_task_index(50,0,1,9,0,0)==1);
    assert(pjx110_task_index(50,2,(1UL<<17)|1,9,0,0)==2);
    assert(pjx110_task_index(120,255,0,9,0,0)==8);
    assert(pjx110_task_index(99,0,0,8,0,0)==3);
    assert(pjx110_task_index(120,0,0,7,0,0)==7);
    assert(pjx110_task_index(120,0,0,8,1,7)==17);
    assert(pjx110_task_index(120,0,0,8,1,32)==-1);
    assert(pjx110_misfit_index(1) && pjx110_misfit_index(7));
    assert(!pjx110_misfit_index(0) && !pjx110_misfit_index(8));
    assert(PJX110_DSQ_BASE==3 && PJX110_PCP_BASE==13);
    assert(pjx110_deadline_ms[9]==128 && PJX110_PCP_DEADLINE_MS==20);
    assert(pjx110_md_init(&md,1,PJX110_MD_VERSION,8,8));
    assert(!memcmp(&md.meta.version,"v1.0.0",7));
    assert(md.meta.nr_cpus==32 && md.meta.real_cpus==8);
    assert(md.meta.dump_real_size==350 && PJX110_MD_BYTES==4096);
    assert(md.kern_dump.snap.rq_nr_meta.len==32);
    return 0;
}'''
        with tempfile.TemporaryDirectory() as t:
            out=Path(t)/"native"
            subprocess.run([os.environ.get("CC","cc"),"-std=gnu11","-Wall","-Wextra","-Werror",
                            "-I",str(root/"runtime"),"-I",str(root/"staging"),"-x","c","-","-o",str(out)],
                            input=c,text=True,check=True)
            subprocess.run([str(out)],check=True)
