#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Offline checks of captured module namespace, license and GKI access.
Trusted status means detached signature verified with the candidate's embedded
stock certificate, not just presence of a signature trailer.
No runtime acceptance or arbitrary alternative load order is implied.
"""
import argparse
import collections
import hashlib
import json
import struct
import subprocess
import tempfile
from pathlib import Path
from audit_module_trust import PIN, der_certificates, digest, image_region, fixed_table, check_regions
from stock_image_symbols import recover

GPL = {"GPL", "GPL v2", "GPL and additional rights", "Dual BSD/GPL",
       "Dual MIT/GPL", "Dual MPL/GPL"}
MAGIC = b"~Module signature appended~\n"

def parse(path):
    b=path.read_bytes()
    if b[:6]!=b"\x7fELF\x02\x01" or struct.unpack_from("<H",b,18)[0]!=183:
        raise ValueError("not AArch64 ELF: "+str(path))
    off=struct.unpack_from("<Q",b,40)[0]
    es,n,si=struct.unpack_from("<HHH",b,58)
    if es!=64 or not n or si>=n or off+es*n>len(b):
        raise ValueError("invalid section table")
    hs=[struct.unpack_from("<IIQQQQIIQQ",b,off+i*es) for i in range(n)]
    def data(i):
        p,size=hs[i][4:6]
        if p+size>len(b): raise ValueError("section outside file")
        return b[p:p+size]
    def name(s,i):
        return s[i:s.index(b"\0",i)].decode("ascii")
    names=[name(data(si),x[0]) for x in hs]
    v=data(names.index("__versions"))
    if len(v)%64: raise ValueError("invalid versions")
    imports={name(v[i+8:i+64],0) for i in range(0,len(v),64)}
    ns={}; exports={}; mi=collections.defaultdict(list)
    for entry in data(names.index(".modinfo")).split(b"\0"):
        if b"=" in entry:
            k,value=entry.split(b"=",1)
            mi[k.decode()].append(value.decode(errors="replace"))
    for i,x in enumerate(hs):
        if x[1]!=2: continue
        strings,sym=data(x[6]),data(i)
        if len(sym)%24: raise ValueError("invalid symtab")
        for j in range(0,len(sym),24):
            st,_,_,sec,val,_=struct.unpack_from("<IBBHQQ",sym,j)
            s=name(strings,st)
            if s.startswith("__kstrtabns_") and sec<n and names[sec]=="__ksymtab_strings":
                ns[s[12:]]=name(data(sec),val)
            if s.startswith("__ksymtab_") and sec<n and names[sec] in ("__ksymtab","__ksymtab_gpl"):
                exports[s[10:]]="EXPORT_SYMBOL_GPL" if names[sec]=="__ksymtab_gpl" else "EXPORT_SYMBOL"
    if exports.keys()!=ns.keys():
        raise ValueError("namespace/export metadata differs: "+str(path))
    return imports,{s:(k,ns[s]) for s,k in exports.items()},mi

def verify(path,cert,tmp):
    b=path.read_bytes()
    if not b.endswith(MAGIC): return False
    end=len(b)-len(MAGIC)
    if end<12: raise ValueError("short signature trailer")
    trailer=b[end-12:end]
    size=int.from_bytes(trailer[-4:],"big")
    # PKEY_ID_PKCS7=2; standard module trailer has zero signer/key-id lengths.
    if trailer[2]!=2 or trailer[3:5]!=b"\0\0" or not 0<size<end-12:
        raise ValueError("unsupported signature trailer")
    (tmp/"sig").write_bytes(b[end-12-size:end-12])
    (tmp/"elf").write_bytes(b[:end-12-size])
    subprocess.run(["openssl","cms","-verify","-binary","-inform","DER",
        "-in",str(tmp/"sig"),"-content",str(tmp/"elf"),"-nointern",
        "-certfile",str(cert),"-CAfile",str(cert),"-purpose","any",
        "-out","/dev/null"],check=True,capture_output=True)
    return True

def evaluate(mods,loaded,trusted,kernel,protected,allowed):
    counts=collections.Counter(); issues=[]; providers={}
    for n in sorted(loaded):
        ins,outs,mi=mods[n]
        if not mi.get("license") or any(x not in GPL for x in mi["license"]):
            # Conservative fail-closed: do not simulate proprietary-taint load order.
            issues.append([n,"non-GPL or missing license; manual review required"])
        for s,(kind,ns) in outs.items():
            if s in providers or s in kernel:
                issues.append([n,s,"duplicate provider"])
            providers[s]=(n,kind,ns,n in trusted)
            if n not in trusted and s in protected:
                issues.append([n,s,"unsigned protected export"])
    for n in sorted(loaded):
        ins,_,mi=mods[n]
        for s in sorted(ins):
            if s in kernel: owner,kind,ns,signed=None,*kernel[s],True
            elif s in providers: owner,kind,ns,signed=providers[s]
            else:
                issues.append([n,s,"missing provider"])
                continue
            if ns:
                counts["namespace_imports"]+=1
                if ns not in mi.get("import_ns",[]):
                    issues.append([n,s,"missing namespace",ns])
            if n not in trusted and owner and signed:
                counts["unsigned_to_signed_imports"]+=1
                if s not in allowed: issues.append([n,s,"GKI denied",owner])
            if kind=="EXPORT_SYMBOL_GPL": counts["gpl_imports"]+=1
    return {"permission_gate":"BLOCKED" if issues else "PASS",
            "counts":dict(counts),"module_exports":len(providers),
            "namespaced_module_exports":sum(bool(x[2]) for x in providers.values()),
            "issues":issues,"flash_allowed":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("module_dir",type=Path)
    p.add_argument("loaded_names",type=Path)
    p.add_argument("report",type=Path)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    loaded={n.replace("-","_") for n in a.loaded_names.read_text().split()}
    files={}
    for f in sorted(a.module_dir.rglob("*.ko")):
        n=f.stem.replace("-","_")
        if n in files and digest(f.read_bytes())!=digest(files[n].read_bytes()):
            raise ValueError("distinct same-name modules "+n)
        files[n]=f
    if not loaded or not loaded<=files.keys(): raise ValueError("incomplete loaded set")
    data=(a.report/"Image").read_bytes(); records=recover(data)
    gate=check_regions(data,records,(a.report/"kernel.config").read_text())
    if gate["module_trust_gate"]!="PASS": raise ValueError("candidate trust gate blocked")
    certs=der_certificates(image_region(data,records,"__cert_list_start","__cert_list_end"))
    der=next(c for c in certs if digest(c)==PIN)
    trusted=set()
    with tempfile.TemporaryDirectory() as d:
        tmp=Path(d); (tmp/"cert.der").write_bytes(der); cert=tmp/"cert.pem"
        subprocess.run(["openssl","x509","-inform","DER","-in",str(tmp/"cert.der"),"-out",str(cert)],check=True)
        for n,f in files.items():
            if verify(f,cert,tmp): trusted.add(n)
    kernel={}
    for line in (a.report/"vmlinux.symvers").read_text().splitlines():
        fields=line.split()
        if len(fields) not in (4,5) or fields[2]!="vmlinux" or fields[1] in kernel:
            raise ValueError("invalid kernel export row")
        kernel[fields[1]]=(fields[3],fields[4] if len(fields)==5 else "")
    mods={n:parse(f) for n,f in files.items()}
    r=evaluate(mods,loaded,trusted,kernel,
        set(fixed_table(data,records,"gki_protected_exports_symbols")),
        set(fixed_table(data,records,"gki_unprotected_symbols")))
    r.update({"image_sha256":digest(data),"loaded_modules":len(loaded),
              "unique_modules":len(files),"verified_signatures":len(trusted),
              "inventory_sha256":digest("".join(f"{digest(files[n].read_bytes())}  {n}\n" for n in sorted(files)).encode()),
              "loaded_name_sha256":digest(("\n".join(sorted(loaded))+"\n").encode())})
    a.output.write_text(json.dumps(r,indent=2)+"\n")
    print(json.dumps(r,indent=2))
    return int(r["permission_gate"]!="PASS")

if __name__=="__main__": raise SystemExit(main())
