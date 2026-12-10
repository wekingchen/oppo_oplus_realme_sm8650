#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Verify the built-in module trust anchor and GKI protection lists.
Never bypass module signature or export protection. No private key needed.
Static evidence only; a passing report is not a module-load or boot test.
"""
import argparse
import base64
import hashlib
import json
import re
import struct
from pathlib import Path

from stock_image_symbols import recover

ROOT = Path(__file__).resolve().parents[1]
CERT = ROOT / "trust/pjx110-stock-module.pem"
PIN = "57d3a40bdf817c23e966cb734aeef05e6fe95c6951c9ddc5487e88931c8b495e"
PROTECTED_PIN = "e365918b88b27e3cc95836a0c92e64f8b9bd48deae62af8644e6218a4b95f907"
UNPROTECTED_PIN = "1fc745bd6da20b68b6040f3249ef75e04bfd5b7f237e0fa639b57a07066f6f19"
REQUIRED = frozenset("""arc4_crypt arc4_setkey rfkill_alloc rfkill_blocked
rfkill_destroy rfkill_find_type rfkill_get_led_trigger_name rfkill_init_sw_state
rfkill_pause_polling rfkill_register rfkill_resume_polling rfkill_set_hw_state_reason
rfkill_set_led_trigger_name rfkill_set_states rfkill_set_sw_state
rfkill_soft_blocked rfkill_unregister""".split())

def digest(data):
    return hashlib.sha256(data).hexdigest()

def der_certificates(data):
    """Bounded DER SEQUENCE framing; certificate identity is SHA256 pinned.
    This does not itself validate PKCS#7 or certificate trust chains."""
    result = []
    pos = 0
    while pos < len(data):
        if pos+2 > len(data) or data[pos] != 0x30:
            raise ValueError("invalid DER certificate framing")
        size = data[pos+1]
        header = 2
        if size & 0x80:
            n = size & 0x7f
            if not 1 <= n <= 4 or pos+2+n > len(data):
                raise ValueError("invalid DER length")
            size = int.from_bytes(data[pos+2:pos+2+n], "big")
            if size < 128 or data[pos+2] == 0:
                raise ValueError("noncanonical DER length")
            header += n
        end = pos+header+size
        if not size or end > len(data):
            raise ValueError("truncated DER certificate")
        result.append(data[pos:end])
        pos = end
    return result

def checked_pem(path=CERT):
    text = path.read_text("ascii")
    m = re.fullmatch(r"-----BEGIN CERTIFICATE-----\n([A-Za-z0-9+/=\n]+)-----END CERTIFICATE-----\n?",text)
    if not m:
        raise ValueError("expected exactly one public certificate, no other PEM blocks")
    der = base64.b64decode("".join(m.group(1).splitlines()),validate=True)
    if digest(der) != PIN or len(der_certificates(der)) != 1:
        raise ValueError("stock module certificate SHA256 mismatch")
    return der

def symbol_offset(records,name):
    offsets = {off for _,n,off in records if n == name}
    if len(offsets) != 1:
        raise ValueError("missing/ambiguous image symbol: "+name)
    return offsets.pop()

def image_region(data,records,start,end):
    a,b = (symbol_offset(records,n) for n in (start,end))
    if not 0 <= a < b <= len(data):
        raise ValueError("invalid symbol region: "+start)
    return data[a:b]

def fixed_table(data,records,name):
    a = symbol_offset(records,name)
    b = min((off for _,_,off in records if off>a),default=-1)
    if not 0<=a<b<=len(data):
        raise ValueError("invalid symbol table region")
    raw = data[a:b]
    candidates = []
    # The actual kernel generator uses sorted fixed-width C strings.
    # Infer width only if unique, require all string padding to be zero.
    for width in range(10,161):
        count = len(raw)//width
        if count<10 or any(raw[count*width:]):
            continue
        rows=[]
        for i in range(count):
            entry=raw[i*width:(i+1)*width]
            name=entry.rstrip(b"\0")
            if len(name)==width or not re.fullmatch(rb"[A-Za-z0-9_.$]+",name):
                break
            rows.append(name.decode("ascii"))
        if len(rows)==count and rows==sorted(set(rows)):
            candidates.append(rows)
    if len(candidates)!=1:
        raise ValueError("ambiguous/malformed GKI fixed-width symbol table")
    return candidates[0]

def check_regions(data,records,config):
    certs=der_certificates(image_region(data,records,"__cert_list_start","__cert_list_end"))
    fingerprints=[digest(x) for x in certs]
    protected=fixed_table(data,records,"gki_protected_exports_symbols")
    unprotected=fixed_table(data,records,"gki_unprotected_symbols")
    protected_hash=digest(("\n".join(protected)+"\n").encode())
    unprotected_hash=digest(("\n".join(unprotected)+"\n").encode())
    cfg=set(config.splitlines())
    required_cfg={"CONFIG_MODULE_SIG=y","CONFIG_MODULE_SIG_PROTECT=y",
                  "CONFIG_SYSTEM_TRUSTED_KEYRING=y",
                  'CONFIG_SYSTEM_TRUSTED_KEYS="certs/pjx110-stock-module.pem"'}
    issues=[]
    if fingerprints.count(PIN)!=1:
        issues.append("verified stock public module certificate missing or duplicated")
    if protected_hash!=PROTECTED_PIN:
        issues.append("stock GKI protected export table changed")
    if unprotected_hash!=UNPROTECTED_PIN:
        issues.append("audited candidate GKI allowed import table changed")
    if not REQUIRED<=set(protected) or not REQUIRED<=set(unprotected):
        issues.append("required signed-module exports or permitted imports absent")
    if not required_cfg<=cfg:
        issues.append("required signature protection/trust configuration absent")
    return {"module_trust_gate":"BLOCKED" if issues else "PASS",
            "certificate_sha256":fingerprints,
            "stock_certificate_sha256":PIN,
            "protected_count":len(protected),
            "protected_sha256":protected_hash,
            "unprotected_count":len(unprotected),
            "unprotected_sha256":unprotected_hash,
            "required_protected_count":len(REQUIRED),
            "issues":issues,"flash_allowed":False,
            "scope":"static built-in trust anchor and GKI tables; not runtime signature acceptance"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--prepare",type=Path,help="write verified public PEM to temporary kernel source")
    p.add_argument("--report",type=Path,help="candidate artifact directory")
    a=p.parse_args()
    checked_pem()
    if a.prepare is not None:
        dest=a.prepare/"certs/pjx110-stock-module.pem"
        if dest.exists():
            raise ValueError("refuse overwrite of trust anchor")
        dest.write_bytes(CERT.read_bytes())
    if a.report is not None:
        data=(a.report/"Image").read_bytes()
        try:
            result=check_regions(data,recover(data),(a.report/"kernel.config").read_text())
        except (ValueError,struct.error,IndexError) as e:
            result={"module_trust_gate":"BLOCKED","issues":[str(e)],"flash_allowed":False}
        (a.report/"module-trust.json").write_text(json.dumps(result,indent=2)+"\n")
        print(json.dumps(result,indent=2))
        return int(result["module_trust_gate"]!="PASS")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
