#!/usr/bin/env python3
"""Read actual BTF from the uncompressed ARM64 Image; never infer ABI from CRC."""
import argparse
import hashlib
import json
import struct
from pathlib import Path
from tools import stock_btf_report

MAGIC = b'\x9f\xeb\x01\x00\x18\x00\x00\x00'
# BTF v1 kinds: fixed-size extras for INT, ARRAY, VAR, DECL_TAG;
# others are sized by vlen (or zero).
EXTRA = {1:4,2:0,3:12,4:12,5:12,6:8,7:0,8:0,9:0,10:0,11:0,12:0,13:8,14:4,15:12,16:0,17:4,18:0,19:12}

def parse_btf(data):
    if len(data)<24 or data[:8]!=MAGIC:
        raise ValueError("unsupported BTF header")
    _,_,_,h,to,tl,so,sl=struct.unpack_from('<HBBIIIII',data)
    if to!=0 or tl<=0 or so!=tl or sl<=0 or h+so+sl!=len(data):
        raise ValueError("invalid BTF bounds")
    strings=data[h+so:h+so+sl]
    if strings[0]!=0 or strings[-1]!=0:
        raise ValueError("invalid BTF strings")
    def name(o):
        if o>=len(strings):
            raise ValueError("BTF string offset out of bounds")
        return strings[o:strings.index(b'\0',o)].decode('utf-8',errors='replace')
    p,end=h,h+tl
    types=[None]
    while p<end:
        if p+12>end:
            raise ValueError("truncated BTF type")
        n,info,size=struct.unpack_from('<III',data,p)
        p+=12
        k,v,flag=(info>>24)&31,info&65535,info>>31
        if k not in EXTRA:
            raise ValueError(f"unknown BTF kind {k}")
        step=EXTRA[k]*(1 if k in (1,3,14,17) else v)
        if p+step>end:
            raise ValueError("truncated BTF members")
        members=[]
        if k in (4,5):
            for i in range(v):
                mn,mt,off=struct.unpack_from('<III',data,p+i*12)
                members.append((name(mn),mt,off&0xffffff if flag else off,
                                off>>24 if flag else 0))
        types.append((name(n),k,size,members))
        p+=step
    if p!=end:
        raise ValueError("BTF type length mismatch")
    return types

def extract_types(image):
    found=[]
    pos=0
    while True:
        i=image.find(MAGIC,pos)
        if i<0:
            break
        pos=i+1
        if i+24>len(image):
            continue
        _,_,_,h,to,tl,so,sl=struct.unpack_from('<HBBIIIII',image,i)
        end=i+h+so+sl
        if to!=0 or tl<=0 or so!=tl or sl<=0 or end>len(image) or image[i+h+so]!=0:
            continue
        try:
            types=parse_btf(image[i:end])
        except (ValueError,struct.error):
            continue
        names={t[0] for t in types[1:] if t[1]==4}
        if {"task_struct","rq","sched_ext_entity"}<=names:
            found.append((i,types))
    if len(found)!=1:
        raise ValueError(f"expected one kernel BTF section; found {len(found)}")
    return found[0]

def offsets(types, struct_name, member):
    def walk(i,base=0,seen=frozenset()):
        if i<=0 or i>=len(types) or i in seen:
            raise ValueError("invalid anonymous BTF member type")
        for n,t,o,width in types[i][3]:
            if n==member:
                if width or (base+o)%8:
                    raise ValueError(f"non-byte field {struct_name}.{member}")
                yield (base+o)//8
            elif not n and 0<t<len(types) and types[t][1] in (4,5):
                yield from walk(t,base+o,seen|{i})
    variants=[]
    for i,t in enumerate(types[1:],1):
        if t[0]==struct_name and t[1]==4:
            variants.append(tuple(sorted(set(walk(i)))))
    if not variants or any(v!=variants[0] for v in variants) or len(variants[0])>1:
        raise ValueError(f"missing or ambiguous layout for {struct_name}.{member}")
    return variants[0][0] if variants[0] else None

def fingerprint_checks(structs, expected):
    checks=[]
    for item in expected:
        variants=structs.get(item["struct"],[])
        expected_extra=item.get("allowed_extra_members",[])
        # Only the two explicitly declared SYSVIPC additions can be excluded.
        # Require the entire member record exactly once, not merely its name.
        extras_ok=True
        normalized=[]
        for v in variants:
            members=list(v["members"])
            for extra in expected_extra:
                if members.count(extra)!=1:
                    extras_ok=False
                else:
                    members.remove(extra)
            normalized.append({**v,"members":members})
        digest=hashlib.sha256(json.dumps(normalized,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        sizes=[v["bytes"] for v in variants]
        checks.append({**item,"actual_sizes":sizes,"actual_sha256":digest,
                       "allowed_extra_members_match":extras_ok,
                       "match":extras_ok and sizes==[item["bytes"]] and digest==item["sha256"]})
    return checks

def inspect(image, baseline):
    off,types=extract_types(image)
    checks=[]
    for item in baseline["checks"]:
        actual=offsets(types,item["struct"],item["member"])
        checks.append({**item,"actual":f"0x{actual:x}" if actual is not None else None,
                       "match":actual==int(item["expected"],16)})
    structures=[]
    if baseline.get("struct_fingerprints"):
        detail=stock_btf_report.report(*stock_btf_report.extract(image))
        structures=fingerprint_checks(detail["structs"],baseline["struct_fingerprints"])
    all_checks=checks+structures
    return {"layout_gate":"PASS" if all(c["match"] for c in all_checks) else "BLOCKED",
            "diagnostic_gate":"PASS" if all(c["match"] for c in all_checks if c["required_this_round"]) else "BLOCKED",
            "btf_offset":hex(off),"type_count":len(types)-1,"checks":checks,
            "struct_checks":structures,"stock_btf_sha256":baseline.get("stock_btf_sha256"),
            "scope":"Selected offsets and direct-member type/size/offset fingerprints; not recursive ABI or runtime proof",
            "flash_allowed":False}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("report",type=Path)
    args=p.parse_args()
    baseline=json.loads((Path(__file__).parent/"abi/pjx110-layout.json").read_text())
    try:
        result=inspect((args.report/"Image").read_bytes(),baseline)
    except (ValueError,struct.error,OSError,IndexError,KeyError) as e:
        result={"layout_gate":"BLOCKED","diagnostic_gate":"BLOCKED","error":str(e),"flash_allowed":False}
    payload=json.dumps(result,indent=2)
    (args.report/"abi-layout.json").write_text(payload+"\n")
    print(payload)
    return int(result["diagnostic_gate"]!="PASS")

if __name__=="__main__":
    raise SystemExit(main())
