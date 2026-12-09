#!/usr/bin/env python3
"""Offline PJX110 BTF evidence. Outputs type metadata, never kernel addresses or image bytes."""
import argparse
import gzip
import hashlib
import json
import struct
from pathlib import Path

MAGIC = b'\x9f\xeb\x01\x00\x18\x00\x00\x00'
EXTRA = {1:4,2:0,3:12,4:12,5:12,6:8,7:0,8:0,9:0,10:0,11:0,12:0,13:8,14:4,15:12,16:0,17:4,18:0,19:12}
STRUCTS = ('task_struct','rq','sched_ext_entity','scx_sched_task_stats','scx_rq','scx_dispatch_q','rq_flags','scx_iso_masks','walt_task_struct','walt_rq','cpumask','task_group','md_info_t','md_meta_t','kernel_info_t','meta_desc_t','hmbird_switch_t','panic_snapshot_t','snap_misc_t','ko_info_t','module','modversion_info','kernel_symbol','tracepoint','tracepoint_func','static_call_key','static_key','sched_entity','cfs_rq','rt_rq','dl_rq','scx_task_iter','file','inode','mm_struct','net_device','sk_buff','sock','cgroup','cgroup_subsys_state','css_set','kernfs_node','nsproxy','cred','pid','user_namespace','ipc_namespace','module_layout')
VARIABLES = ('iso_masks','__scx_ops_enabled','non_ext_task','ext_module_loaded','hmbird_dir')
FUNCTIONS = ('scx_get_md_info','task_is_scx','scx_select_cpu_dfl','check_preempt_curr_scx','cpu_cluster','consume_dispatch_q','__traceiter_android_vh_get_util','__traceiter_android_vh_hmbird_update_load','__traceiter_android_vh_scx_cpu_exclusive','__traceiter_android_vh_scx_consume_dsq_allowed','__traceiter_android_vh_check_preempt_curr_scx')

def parse(data):
    if len(data)<24 or data[:8]!=MAGIC:
        raise ValueError('not BTF v1')
    _,_,_,h,to,tl,so,sl=struct.unpack_from('<HBBIIIII',data)
    if to!=0 or tl<=0 or so!=tl or sl<=0 or h+so+sl!=len(data):
        raise ValueError('invalid BTF bounds')
    strings=data[h+so:]
    if strings[0]!=0 or strings[-1]!=0:
        raise ValueError('invalid BTF string table')
    def name(o):
        if o>=len(strings): raise ValueError('invalid BTF string offset')
        return strings[o:strings.index(b'\0',o)].decode('utf-8','replace')
    types=[{'name':'void','kind':0,'value':0}]
    p,end=h,h+tl
    while p<end:
        if p+12>end: raise ValueError('truncated BTF type')
        n,info,value=struct.unpack_from('<III',data,p); p+=12
        k,v,flag=(info>>24)&31,info&65535,info>>31
        if k not in EXTRA: raise ValueError('unknown BTF kind')
        step=EXTRA[k]*(1 if k in (1,3,14,17) else v)
        if p+step>end: raise ValueError('truncated BTF payload')
        t={'name':name(n),'kind':k,'value':value}
        if k in (4,5):
            t['members']=[{'name':name(mn),'type':mt,'bit_offset':off&0xffffff if flag else off,'bit_width':off>>24 if flag else 0} for mn,mt,off in struct.iter_unpack('<III',data[p:p+step])]
        elif k==3:
            t['element'],t['index'],t['count']=struct.unpack_from('<III',data,p)
        elif k==13:
            t['parameters']=[{'name':name(nm),'type':tid} for nm,tid in struct.iter_unpack('<II',data[p:p+step])]
        types.append(t);p+=step
    if p!=end: raise ValueError('invalid BTF type length')
    return types

def extract(data):
    if data.startswith(b'ANDROID!'):
        if len(data)<44: raise ValueError('truncated boot header')
        size=struct.unpack_from('<I',data,8)[0]
        version=struct.unpack_from('<I',data,40)[0]
        if version not in (3,4) or size==0 or 4096+size>len(data):
            raise ValueError('unsupported boot header; use raw BTF or uncompressed Image')
        data=data[4096:4096+size]
    if data.startswith(b'\x1f\x8b'): data=gzip.decompress(data)
    if data[:4] in (b'\x02\x21\x4c\x18',b'\x04\x22\x4d\x18'):
        raise ValueError('LZ4-compressed kernel: decompress locally first, or collect /sys/kernel/btf/vmlinux')
    found=[];pos=0
    while True:
        i=data.find(MAGIC,pos)
        if i<0: break
        pos=i+1
        if i+24>len(data): continue
        _,_,_,h,to,tl,so,sl=struct.unpack_from('<HBBIIIII',data,i)
        end=i+h+so+sl
        if to!=0 or tl<=0 or so!=tl or sl<=0 or end>len(data) or data[i+h+so]!=0: continue
        try: types=parse(data[i:end])
        except (ValueError,struct.error): continue
        names={t['name'] for t in types if t['kind']==4}
        if {'task_struct','rq','sched_ext_entity'}<=names: found.append((types,hashlib.sha256(data[i:end]).hexdigest()))
    if len(found)!=1: raise ValueError(f'expected one kernel BTF, found {len(found)}')
    return found[0]

def report(types, digest):
    def describe(i,seen=frozenset()):
        if not 0<=i<len(types) or i in seen: raise ValueError('invalid or cyclic type reference')
        t=types[i];k=t['kind'];v=t['value'];n=t['name'];seen=seen|{i}
        if k==2:
            target=types[v]
            return {'kind':'pointer','bytes':8,'target':target['name'] or describe(v,seen)}
        if k in (8,9,10,11,18): return {'kind':k,'name':n,'base':describe(v,seen)}
        if k==3: return {'kind':'array','count':t['count'],'element':describe(t['element'],seen)}
        if k in (1,4,5,6,16,19): return {'kind':k,'name':n,'bytes':v}
        return {'kind':k,'name':n}
    def members(i,base=0,seen=frozenset()):
        if i in seen: raise ValueError('cyclic embedded aggregate')
        for m in types[i]['members']:
            off=base+m['bit_offset']; t=types[m['type']]
            if not m['name'] and t['kind'] in (4,5):
                yield from members(m['type'],off,seen|{i})
            else: yield {'name':m['name'],'bit_offset':off,'bit_width':m['bit_width'],'type':describe(m['type'])}
    def aggregate(i):
        t=types[i]
        return {'bytes':t['value'],'members':list(members(i))}
    def unique(seq):
        return list({json.dumps(x,sort_keys=True):x for x in seq}.values())
    structs={n:unique(aggregate(i) for i,t in enumerate(types) if t['kind']==4 and t['name']==n) for n in STRUCTS}
    variables={}
    for n in VARIABLES:
        out=[]
        for t in types:
            if t['kind']!=14 or t['name']!=n: continue
            i=t['value']; item={'type':describe(i)}
            while types[i]['kind'] in (8,9,10,11,18): i=types[i]['value']
            if types[i]['kind'] in (4,5): item['layout']=aggregate(i)
            out.append(item)
        variables[n]=unique(out)
    functions={}
    for n in FUNCTIONS:
        out=[]
        for t in types:
            if t['kind']!=12 or t['name']!=n: continue
            proto=types[t['value']]
            if proto['kind']!=13: raise ValueError('invalid function prototype')
            out.append({'return':describe(proto['value']),'parameters':[{'name':p['name'],'type':describe(p['type'])} for p in proto['parameters']]})
        functions[n]=unique(out)
    return {'schema':1,'btf_sha256':digest,'type_count':len(types)-1,'structs':structs,'variables':variables,'functions':functions,'flash_allowed':False}

def compare(stock,candidate):
    if stock.get('schema')!=1 or candidate.get('schema')!=1: raise ValueError('unsupported evidence schema')
    changes={}
    for group in ('structs','variables','functions'):
        changes[group]={n:{'stock':v,'candidate':candidate[group].get(n,[])} for n,v in stock[group].items() if v!=candidate[group].get(n,[])}
    return {'schema':1,'stock_btf_sha256':stock['btf_sha256'],'candidate_btf_sha256':candidate['btf_sha256'],'differences':changes,'flash_allowed':False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('input',type=Path,help='raw BTF, uncompressed Image, or local boot.img (raw/gzip kernel)')
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--compare-stock',type=Path,help='stock report JSON, compare against this input')
    a=p.parse_args()
    try:
        r=report(*extract(a.input.read_bytes()))
        if a.compare_stock: r=compare(json.loads(a.compare_stock.read_text(encoding='utf-8')),r)
        a.output.write_text(json.dumps(r,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    except (ValueError,OSError,struct.error,IndexError,KeyError) as e:
        p.exit(1,f'BTF evidence failed: {e}\n')
    print('Wrote type metadata only:',a.output)

if __name__=='__main__': main()
