import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

root=Path(__file__).parent
spec=importlib.util.spec_from_file_location("dsq",root/"patches/restore-scx-dsq-accounting.py")
port=importlib.util.module_from_spec(spec)
spec.loader.exec_module(port)

class QueueAccountingTests(unittest.TestCase):
    def test_patch_and_success_only_accounting(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"kernel/sched/ext.c"
            p.parent.mkdir(parents=True)
            p.write_text("\n".join(old for old,_ in port.EDITS))
            port.apply(Path(t))
            c=p.read_text()
            self.assertIn("if (!dsq->nr) {\n\t\tdsq->last_consume_at = jiffies;",c)
            self.assertIn("if (likely(moved)) {",c)
            self.assertIn("time_after(consume_started, (unsigned long)dsq->last_consume_at)",c)
            self.assertIn("double_unlock_balance(rq, task_rq);\n\tif (likely(moved))",c)
            self.assertNotIn("dsq->is_timeout = true",c)
            with self.assertRaises(ValueError):
                port.apply(Path(t))

    def test_missing_anchor_leaves_file_unchanged(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"kernel/sched/ext.c"
            p.parent.mkdir(parents=True)
            p.write_text("\n".join(old for old,_ in port.EDITS[:-1]))
            before=p.read_bytes()
            with self.assertRaises(ValueError):
                port.apply(Path(t))
            self.assertEqual(p.read_bytes(),before)

    def test_compiled_mask_policy(self):
        # Deliberately synthetic masks, not asserted to be PJX110 factory policy.
        c=r'''
#include <assert.h>
#include "pjx110-cpu-policy.h"
int main(void) {
    struct pjx110_mask_policy p={.ex_free=0x80,.exclusive=0x40,.partial=0x20,.big=0x1c,.little=3};
    assert(pjx110_masks_valid(&p,255));
    assert(pjx110_cpu_classify(&p,255,255,0,0)==PJX110_LITTLE);
    assert(pjx110_cpu_classify(&p,255,255,2,0)==PJX110_BIG);
    assert(pjx110_cpu_classify(&p,255,255,5,0)==PJX110_PARTIAL);
    assert(pjx110_cpu_classify(&p,255,255,6,0)==PJX110_EXCLUSIVE);
    assert(pjx110_cpu_classify(&p,255,255,7,0)==PJX110_EX_FREE);
    assert(pjx110_cpu_classify(&p,255,255,0,1)==PJX110_EXCLUSIVE);
    assert(pjx110_cpu_classify(&p,255,127,7,1)==PJX110_INVALID);
    assert(pjx110_cpu_classify(&p,255,255,32,0)==PJX110_INVALID);
    p.big |= 1; assert(!pjx110_masks_valid(&p,255));
    assert(pjx110_cpu_classify(&p,255,255,0,0)==PJX110_INVALID);
    p.big=0x1c; p.ex_free=0; assert(!pjx110_masks_valid(&p,255));
    p.ex_free=0x180; assert(!pjx110_masks_valid(&p,255));
    assert(!pjx110_masks_valid(&p,0));
    return 0;
}'''
        with tempfile.TemporaryDirectory() as t:
            out=Path(t)/"mask-test"
            subprocess.run([os.environ.get("CC","cc"),"-std=gnu11","-Wall","-Wextra","-Werror",
                            "-I",str(root/"staging"),"-x","c","-","-o",str(out)],
                            input=c,text=True,check=True)
            subprocess.run([str(out)],check=True)
