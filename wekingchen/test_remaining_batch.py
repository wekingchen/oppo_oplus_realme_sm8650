import os
import subprocess
import tempfile
import unittest
from pathlib import Path

class RemainingBatchTests(unittest.TestCase):
    def test_compiled_vendor_policy_and_minidump(self):
        # Synthetic values only. No stock masks or metadata version inferred.
        c=r'''
#include <assert.h>
#include "pjx110-vendor-policy.h"
#include "pjx110-minidump-record.h"
static int mode, calls;
static void util(int cpu,const void *p,unsigned long long *v) {
    calls++;
    if(mode==1) return;
    *v=p ? 321 : (unsigned int)(cpu*100);
}
static void exclusive(int cpu,int *v) { *v=cpu==7; }
static void allow(void *rq,void *rf,int type,int *v) {
    assert(rq && rf);
    if(type==PJX110_PERIOD) *v=0;
    if(mode==2) *v=3;
}
int main(void) {
    struct pjx110_mask_policy m={128,64,32,28,3}, out={0};
    struct pjx110_vendor_ops ops={util,exclusive,allow};
    struct pjx110_vendor_snapshot s;
    unsigned long long v=123;
    int dummy=1;
    struct md_info_t md;
    struct hmbird_switch_t rec={10,1,2,3};
    struct snap_misc_t misc={0};
    u64 q[10]={42}, r[32]={2}, scx[32]={1};
    unsigned int i;
    assert(pjx110_init_masks(&out,&m,255));
    m.big |= 1;
    assert(!pjx110_init_masks(&out,&m,255));
    assert(out.big==28);
    assert(!pjx110_read_util(&ops,0,0,0,255,255,&v));
    assert(calls==0 && v==123);
    assert(!pjx110_read_util(&ops,1,7,0,255,127,&v));
    assert(!pjx110_read_util(&ops,1,32,0,255,255,&v));
    assert(!pjx110_read_util(&ops,1,0,&dummy,255,255,&v));
    assert(pjx110_read_util(&ops,1,0,0,255,255,&v) && v==0);
    assert(pjx110_read_util(&ops,1,-1,&dummy,255,255,&v) && v==321);
    mode=1;
    assert(!pjx110_read_util(&ops,1,1,0,255,255,&v) && v==321);
    mode=0;
    assert(pjx110_sample_vendor(&ops,1,&out,255,255,7,&dummy,&dummy,&s));
    assert(s.cpu_class==PJX110_EXCLUSIVE && s.cpu_util==700);
    assert(!pjx110_vendor_permits(&s,PJX110_PERIOD,0));
    assert(pjx110_vendor_permits(&s,PJX110_NON_PERIOD,0));
    assert(!pjx110_vendor_permits(&s,PJX110_LOCAL_PCP,0));
    assert(pjx110_vendor_permits(&s,PJX110_LOCAL_PCP,1));
    assert(!pjx110_vendor_permits(&s,(enum pjx110_vendor_queue)9,1));
    mode=2;
    assert(!pjx110_sample_vendor(&ops,1,&out,255,255,7,&dummy,&dummy,&s));
    assert(s.period_allowed==0 && s.nonperiod_allowed==1);
    assert(!pjx110_md_init(&md,0,999,8,8));
    assert(!pjx110_md_init(&md,1,999,9,8));
    assert(pjx110_md_init(&md,1,999,8,8));
    assert(md.meta.version==999 && md.meta.dump_real_size==350);
    assert(md.kern_dump.sw_rec_meta.len==20);
    assert(md.kern_dump.excep_rec_meta.len==135);
    for(i=0;i<7;i++){rec.switch_at=i;assert(pjx110_md_switch(&md,&rec));}
    assert(md.kern_dump.sw_idx==2 && md.kern_dump.sw_rec[1].switch_at==6);
    for(i=0;i<6;i++)assert(pjx110_md_exception(&md,26,i));
    assert(md.kern_dump.excep_idx[26]==1 && md.kern_dump.excep_rec[26][0]==5);
    assert(!pjx110_md_exception(&md,27,0));
    assert(!pjx110_md_snapshot(&md,q,9,r,scx,32,&misc));
    misc.snap_time=123;
    assert(pjx110_md_snapshot(&md,q,10,r,scx,32,&misc));
    assert(md.kern_dump.snap.runnable_at[0]==42);
    assert(md.kern_dump.snap.rq_nr[0]==2 && md.kern_dump.snap.scxrq_nr[0]==1);
    assert(md.kern_dump.snap.snap_misc.snap_time==123);
    return 0;
}'''
        with tempfile.TemporaryDirectory() as t:
            out=Path(t)/"batch"
            subprocess.run([os.environ.get("CC","cc"),"-std=gnu11","-Wall","-Wextra","-Werror",
                            "-I",str(Path(__file__).parent/"staging"),"-x","c","-","-o",str(out)],
                            input=c,text=True,check=True)
            subprocess.run([str(out)],check=True)
