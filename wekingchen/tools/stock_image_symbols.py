#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Offline image-relative symbols from the pinned ARM64 Android 6.1 format.

Requires an original unmodified boot or Image, not a running kernel, a dump
of live addresses or an APatch-modified boot. BTF identity is mandatory
unless explicitly inspecting a diagnostic candidate. No writes to a device.
"""
import argparse
import bisect
import gzip
import hashlib
import json
import struct
from pathlib import Path
from stock_btf_report import extract as extract_btf

STOCK_BTF = "0046d06e8dca121f4daabb67f073db89175b7c7c334975c74924000689f7944d"
STOCK_RELEASE = b"6.1.157-android14-11-o-g00d81d97d759"
DIGITS = b''.join(bytes([c, 0]) for c in range(48, 58))
MAX_SYMS = 1500000
TARGETS = ('init_isolate_cpus','cpu_cluster','scx_get_md_info','init_md_meta',
           'panic_blk_init','hmbird_panic_handler','scx_switch_log',
           'consume_period_dsq','consume_non_period_dsq','consume_timeout_dsq',
           'consume_pcp_dsq','consume_hmbird_global_dsq','find_idx_from_task',
           'partial_dynamic_ctrl','check_preempt_curr_scx','iso_masks','md_info',
           'gdsqs','pcp_ldsq','scx_ops_enable','init_sched_ext_class')

def align8(n):
    return (n + 7) & ~7

def tokens_from_image(data):
    pos = 0
    while True:
        d = data.find(DIGITS, pos)
        if d < 0:
            return
        pos = d + 1
        for i in range(align8(d + len(DIGITS)), min(d + 4096, len(data)-511), 8):
            if data[i:i+2] != b'\0\0':
                continue
            v = struct.unpack_from('<256H', data, i)
            if not 256 <= v[-1] < 4096 or not all(1 <= y-x <= 128 for x,y in zip(v,v[1:])):
                continue
            start = d - v[48]
            if start < 0 or start % 8:
                continue
            end = data.find(b'\0', start+v[-1], i)
            if end < 0 or align8(end+1) != i or any(data[end+1:i]):
                continue
            bounds = (*v, end+1-start)
            ts = [data[start+x:start+y] for x,y in zip(bounds,bounds[1:])]
            if not all(t.endswith(b'\0') and all(32<=c<127 for c in t[:-1]) for t in ts):
                continue
            if any(ts[c] != bytes([c,0]) for c in range(48,58)):
                continue
            yield start, [t[:-1] for t in ts]

def sequences_before(data, end):
    # Android 6.1 stores a three-byte big-endian permutation sorted by name.
    # Recover count from a complete permutation, not an arbitrary nearby word.
    for pad in range(8):
        if any(data[end-pad:end]):
            continue
        p = end-pad
        seen = set()
        highest = -1
        while p >= 3 and len(seen) < MAX_SYMS:
            p -= 3
            v = int.from_bytes(data[p:p+3], 'big')
            if v >= MAX_SYMS or v in seen:
                break
            seen.add(v)
            highest = max(highest, v)
            if len(seen) >= 10000 and highest+1 == len(seen) and p % 8 == 0:
                yield p, len(seen)

def decode_at(data, token, seq, n):
    mcount = (n+255)//256
    marker = seq-align8(mcount*4)
    if marker < 0 or any(data[marker+mcount*4:seq]):
        return
    marks = struct.unpack_from('<%dI' % mcount, data, marker)
    if marks[0] != 0 or not all(0 < y-x <= 256*16385 for x,y in zip(marks,marks[1:])):
        return
    end = marker-marks[-1]
    if end < 8:
        return
    lo = max(8, end-256*16385-8)
    pattern = struct.pack('<I', n)+b'\0'*4
    p = lo
    while True:
        p = data.find(pattern,p,end)
        if p < 0:
            return
        countpos = p
        p += 1
        if countpos % 8:
            continue
        names_start = countpos+8
        cursor = names_start
        names = []
        valid = True
        for idx in range(n):
            if cursor >= marker or (idx%256==0 and cursor-names_start != marks[idx//256]):
                valid=False; break
            length = data[cursor]; cursor += 1
            if length & 0x80:
                if cursor >= marker or data[cursor] & 0x80:
                    valid=False; break
                length=(length&127)|(data[cursor]<<7); cursor+=1
            if not length or cursor+length>marker:
                valid=False; break
            expanded=b''.join(token[c] for c in data[cursor:cursor+length])
            cursor+=length
            if len(expanded)<2 or expanded[0] not in b'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz?' or len(expanded)>4096:
                valid=False;break
            names.append(expanded)
        if not valid or align8(cursor)!=marker or any(data[cursor:marker]):
            continue
        previous=b''
        for i in range(n):
            j=int.from_bytes(data[seq+3*i:seq+3*i+3], 'big')
            if j>=n or names[j][1:]<previous:
                valid=False;break
            previous=names[j][1:]
        if not valid:
            continue
        addr_start=countpos-8-align8(n*4)
        if addr_start<0 or any(data[addr_start+n*4:countpos-8]):
            continue
        base=struct.unpack_from('<Q',data,countpos-8)[0]
        offsets=struct.unpack_from('<%dI'%n,data,addr_start)
        image_size=struct.unpack_from('<Q',data,16)[0]
        if (base >> 48)!=0xffff or offsets[0]!=0 or names[0]!=b'T_text' or any(x>y for x,y in zip(offsets,offsets[1:])) or offsets[-1]>image_size:
            continue
        return [(name[0:1].decode(),name[1:].decode('ascii'),off) for name,off in zip(names,offsets)]

def recover(data):
    if len(data)<64 or data[56:60]!=b'ARMd':
        raise ValueError('expected uncompressed ARM64 Linux Image')
    found=[]
    for t,token in tokens_from_image(data):
        for seq,n in sequences_before(data,t):
            records=decode_at(data,token,seq,n)
            if records:
                found.append(records)
    if len(found)!=1:
        raise ValueError('expected exactly one validated kallsyms table; found %d'%len(found))
    return found[0]

def unpack_image(data):
    if data.startswith(b'ANDROID!'):
        if len(data)<4096: raise ValueError('truncated boot header')
        size=struct.unpack_from('<I',data,8)[0]
        version=struct.unpack_from('<I',data,40)[0]
        if version not in (3,4) or size<=0 or 4096+size>len(data):
            raise ValueError('only complete boot v3/v4 supported')
        data=data[4096:4096+size]
    if data.startswith(b'\x1f\x8b'):
        data=gzip.decompress(data)
    if data[:4] in (b'\x02\x21\x4c\x18',b'\x04\x22\x4d\x18'):
        raise ValueError('LZ4 kernel: decompress boot kernel locally first')
    return data

def summarize(data, records):
    offsets=sorted(set(r[2] for r in records))
    matches={name:[] for name in TARGETS}
    for kind,name,off in records:
        if name not in matches: continue
        i=bisect.bisect_right(offsets,off)
        end=offsets[i] if i<len(offsets) else None
        row={'kind':kind,'image_offset':hex(off),'next_symbol_offset':hex(end) if end is not None else None}
        if kind in ('T','t') and end is not None and 0<=off<end<=len(data) and end-off<=131072:
            row['code_bytes']=end-off
            row['code_sha256']=hashlib.sha256(data[off:end]).hexdigest()
        matches[name].append(row)
    return {'symbol_count':len(records),'image_sha256':hashlib.sha256(data).hexdigest(),'targets':matches,'flash_allowed':False}

def inspect(data, diagnostic=False):
    if len(data)<64 or data[56:60]!=b'ARMd':
        raise ValueError('expected uncompressed ARM64 Linux Image')
    _, digest = extract_btf(data)
    if not diagnostic and digest != STOCK_BTF:
        raise ValueError('BTF fingerprint differs from the collected PJX110 stock kernel')
    if not diagnostic and STOCK_RELEASE not in data:
        raise ValueError('stock kernel release string is absent')
    result=summarize(data,recover(data))
    result.update({'btf_sha256':digest,'stock_btf_match':digest==STOCK_BTF,
                   'mode':'diagnostic-candidate' if diagnostic else 'stock-evidence',
                   'scope':'Image-relative symbol boundaries; not proof of stock behavior or boot authenticity'})
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('image',type=Path)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--diagnostic-candidate',action='store_true')
    a=p.parse_args()
    try:
        data=unpack_image(a.image.read_bytes())
        a.output.write_text(json.dumps(inspect(data,a.diagnostic_candidate),indent=2)+'\n')
    except (OSError,ValueError,struct.error,IndexError) as e:
        p.exit(1,str(e)+'\n')
    print('Wrote image-relative symbol metadata only:',a.output)

if __name__=='__main__':
    main()
