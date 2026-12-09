#!/usr/bin/env python3
"""Offline ARM64 vendor module ABI audit. No images or device data uploaded."""
import argparse
import collections
import hashlib
import json
import struct
from pathlib import Path


def elf(path):
    b = path.read_bytes()
    if b[:6] != b'\x7fELF\x02\x01' or struct.unpack_from('<H', b, 18)[0] != 183:
        raise ValueError(f'{path}: not little-endian AArch64 ELF64')
    off = struct.unpack_from('<Q', b, 40)[0]
    es, n, si = struct.unpack_from('<HHH', b, 58)
    if es != 64 or not n or si >= n or off + es*n > len(b):
        raise ValueError(f'{path}: invalid section table')
    h = [struct.unpack_from('<IIQQQQIIQQ', b, off+i*es) for i in range(n)]
    def data(i):
        p, size = h[i][4:6]
        if p+size > len(b):
            raise ValueError(f'{path}: section outside file')
        return b[p:p+size]
    def name(s, i):
        return s[i:s.index(b'\0', i)].decode('ascii')
    names = [name(data(si), x[0]) for x in h]
    imports, exports = {}, {}
    if '__versions' not in names:
        raise ValueError(f'{path}: missing __versions')
    v = data(names.index('__versions'))
    if len(v)%64:
        raise ValueError(f'{path}: invalid __versions size')
    for i in range(0,len(v),64):
        crc = struct.unpack_from('<Q',v,i)[0]
        imports[name(v[i+8:i+64],0)] = crc
    for idx,x in enumerate(h):
        if x[1] != 2:
            continue
        strings, symtab = data(x[6]), data(idx)
        for i in range(0,len(symtab),24):
            st, _, _, sec, val, _ = struct.unpack_from('<IBBHQQ',symtab,i)
            sym = name(strings,st)
            if not sym.startswith('__crc_'):
                continue
            if sec == 0xfff1:
                crc = val
            elif sec < n and names[sec].startswith('__kcrctab'):
                crc = struct.unpack_from('<I',data(sec),val)[0]
            else:
                continue
            exports[sym[6:]] = crc
    return imports,exports


def audit(root, symvers, loaded_names=None):
    kernel = {}
    for l in symvers.read_text().splitlines():
        v = l.split()
        if len(v)>=4 and v[2]=='vmlinux':
            if v[1] in kernel:
                raise ValueError(f'duplicate kernel export {v[1]}')
            kernel[v[1]]=int(v[0],16)
    if not kernel:
        raise ValueError('no vmlinux exports')
    modules, providers = {}, collections.defaultdict(list)
    hashes = {}
    # Loaded-set mode requires a uniquely identified provider for every
    # requested name; identical copies count once, variants fail closed.
    paths = sorted(root.rglob('*.ko'))
    if loaded_names is not None:
        wanted = {n.removesuffix('.ko').replace('-', '_') for n in loaded_names}
        if not wanted:
            raise ValueError('empty loaded module set')
        selected = {}
        for p in paths:
            name = p.stem.replace('-', '_')
            if name not in wanted:
                continue
            if name in selected:
                if hashlib.sha256(p.read_bytes()).digest() != hashlib.sha256(selected[name].read_bytes()).digest():
                    raise ValueError('different binaries for loaded name '+name)
            else:
                selected[name] = p
        if wanted != selected.keys():
            raise ValueError('missing loaded modules: '+', '.join(sorted(wanted-selected.keys())))
        paths = sorted(selected.values())
    for p in paths:
        k = p.relative_to(root).as_posix()
        ins, outs = elf(p)
        modules[k]=ins
        hashes[k]=hashlib.sha256(p.read_bytes()).hexdigest()
        for s,c in outs.items():
            providers[s].append((k,c))
    if not modules:
        raise ValueError('no modules found')
    counts = collections.Counter()
    issues = []
    for mod,ins in modules.items():
        for s,c in ins.items():
            peers = [(p,v) for p,v in providers[s] if p!=mod]
            if s in kernel:
                state = 'kernel_match' if kernel[s]==c else 'kernel_crc_mismatch'
                if peers:
                    state = 'duplicate_provider'
            elif peers:
                state = 'module_match' if all(v==c for _,v in peers) and len(peers)==1 else 'module_conflict'
            else:
                state = 'unresolved'
            counts[state]+=1
            if state not in ('kernel_match','module_match'):
                issues.append({'module':mod,'symbol':s,'expected':f'0x{c:08x}', 'state':state,'kernel_crc':f'0x{kernel[s]:08x}' if s in kernel else None,'providers':[(p,f'0x{v:08x}') for p,v in peers]})
    # Also reject duplicate providers even when no audited module imports the symbol.
    collisions = [{"symbol":s,"kernel_provider":s in kernel,
                   "module_providers":[p for p,_ in peers]}
                  for s,peers in sorted(providers.items())
                  if peers and (s in kernel or len(peers)>1)]
    fingerprint=hashlib.sha256(''.join(f'{hashes[k]}  {k}\n' for k in sorted(hashes)).encode()).hexdigest()
    return {'module_count':len(modules),'kernel_exports':len(kernel),'counts':dict(counts),
            'scope':'captured_loaded_names' if loaded_names is not None else 'all_supplied_files',
            'issues':issues,'provider_collisions':collisions,'module_inventory_sha256':fingerprint,
            'module_crc_gate':'PASS' if not issues and not collisions else 'BLOCKED',
            'flash_allowed':False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('module_dir',type=Path)
    p.add_argument('symvers',type=Path)
    p.add_argument('--output',type=Path)
    p.add_argument('--loaded-names',type=Path,help='audit an explicit captured /proc/modules name set; never infer from equal CRCs')
    args=p.parse_args()
    r=audit(args.module_dir,args.symvers,args.loaded_names.read_text().split() if args.loaded_names else None)
    s=json.dumps(r,indent=2)+'\n'
    if args.output:
        args.output.write_text(s)
    print(s)
    return int(r['module_crc_gate'] != 'PASS')

if __name__=='__main__':
    raise SystemExit(main())
