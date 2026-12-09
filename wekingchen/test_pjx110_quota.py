import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
root=Path(__file__).parent
spec=importlib.util.spec_from_file_location("quota",root/"patches/restore-pjx110-quota.py")
port=importlib.util.module_from_spec(spec)
spec.loader.exec_module(port)

class QuotaTests(unittest.TestCase):
    def test_actual_runtime_and_reset(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"kernel/sched/ext.c"
            p.parent.mkdir(parents=True)
            p.write_text("\n".join(old for old,_ in port.EDITS))
            port.apply(Path(t))
            self.assertIn("pjx110_account_runtime(rq, curr, delta_exec);",p.read_text())
            self.assertIn("pjx110_reset_rounds();",p.read_text())
            before=p.read_bytes()
            with self.assertRaises(ValueError):
                port.apply(Path(t))
            self.assertEqual(before,p.read_bytes())

    def test_compiled_quota_rounds(self):
        c=r'''
#include <assert.h>
#include "pjx110-native-policy.h"
int main(void) {
    struct pjx110_round r;
    pjx110_round_init(&r);
    assert(r.cursor[0]==5 && r.cursor[1]==8);
    assert(pjx110_quota_ns[5]==32000000ULL && pjx110_quota_ns[6]==20000000ULL);
    assert(pjx110_quota_ns[7]==14000000ULL && pjx110_quota_ns[8]==8000000ULL);
    assert(pjx110_quota_ns[9]==6000000ULL && PJX110_PCP_QUOTA_NS==3000000ULL);
    assert(!pjx110_round_account(&r,-1,~0ULL));
    assert(!pjx110_round_account(&r,4,~0ULL));
    assert(!pjx110_round_account(&r,10,~0ULL));
    assert(!pjx110_round_account(&r,5,31999999ULL));
    assert(r.cursor[0]==5);
    assert(pjx110_round_account(&r,5,1));
    assert(r.cursor[0]==6 && r.cursor[1]==8 && r.used[5]==0);
    assert(pjx110_round_account(&r,7,~0ULL));
    assert(r.cursor[0]==6 && r.used[7]==14000000ULL);
    assert(pjx110_round_account(&r,6,20000000ULL));
    assert(r.cursor[0]==5 && r.sequence[0]==1 && r.used[7]==0);
    assert(pjx110_round_account(&r,8,8000000ULL));
    assert(r.cursor[1]==9 && r.cursor[0]==5);
    assert(pjx110_round_account(&r,9,6000000ULL));
    assert(r.cursor[1]==8 && r.sequence[1]==1);
    assert(pjx110_charge(2999999,~0ULL,PJX110_PCP_QUOTA_NS)==PJX110_PCP_QUOTA_NS);
    pjx110_round_init(&r);
    assert(r.sequence[0]==0 && r.sequence[1]==0);
    return 0;
}'''
        with tempfile.TemporaryDirectory() as t:
            out=Path(t)/"quota"
            subprocess.run([os.environ.get("CC","cc"),"-std=gnu11","-Wall","-Wextra","-Werror",
                "-I",str(root/"runtime"),"-x","c","-","-o",str(out)],input=c,text=True,check=True)
            subprocess.run([str(out)],check=True)

    def test_runtime_uses_vendor_veto_and_unlocked_scan(self):
        h=(root/"runtime/pjx110-native-runtime.h").read_text()
        self.assertIn("if (nonperiod==1)",h)
        self.assertIn("pjx110_round_account(&pjx110_rounds,idx,delta)",h)
        self.assertIn("pjx110_rounds.sequence[group]==seq",h)
        self.assertIn("pjx110_nonperiod(rq,rf,1)",h)
        self.assertIn("pjx110_nonperiod(rq,rf,0)",h)
