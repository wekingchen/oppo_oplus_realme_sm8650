#!/usr/bin/env python3
"""Offline personal-use packaging; no network, private root images or device writes."""
import argparse
import hashlib
import struct
import zipfile
from pathlib import Path

V2_SHA = "31db77a17c57ac3b6c83892f3d42e5822a58ba598ac1b47ba81eff7a7bb0f3a2"
STOCK_ZIP_SHA = "42cbd76928f9db6e267fb069ca826a5e3f616889ad8f9bab5090e4bff40a1ac2"
STOCK_BOOT_SHA = "10021666724f7865aa2caefd06f3b20bf7d5b61446870ca48e10bed3248d858f"
STOCK_RAW_SHA = "1cbf9160d7b8f4aee65f209249ac389e8b23c2884384c4150e41857b569ff681"
RUN31_SHA = "a7aaacb39f6111884ea4183c6a3d9aebcc440c6093a7fc433037dedd6a2065e9"

def h(data):
    return hashlib.sha256(data).hexdigest()

def require(cond, message):
    if not cond:
        raise ValueError(message)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base", type=Path, required=True)
    p.add_argument("--stock", type=Path, required=True)
    p.add_argument("--script", type=Path, default=Path(__file__).resolve().parents[1]/"installer/run31-singlezip-v3.sh")
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    require(not a.output.exists(), "Output exists; refusing overwrite")
    require(h(a.base.read_bytes()) == V2_SHA, "Unexpected v2 base archive")
    require(h(a.stock.read_bytes()) == STOCK_ZIP_SHA, "Unexpected original stock archive")
    with zipfile.ZipFile(a.stock) as z:
        require(z.testzip() is None and len(z.namelist()) == 1, "Stock archive invalid")
        boot = z.read(z.namelist()[0])
    require(len(boot) == 201326592 and h(boot) == STOCK_BOOT_SHA, "Stock boot mismatch")
    require(boot[:8] == b"ANDROID!" and struct.unpack_from("<I", boot, 40)[0] == 4, "Unexpected header")
    k = struct.unpack_from("<I", boot, 8)[0]
    raw = boot[4096:4096+k]
    require(k == 35904000 and h(raw) == STOCK_RAW_SHA, "Stock kernel mismatch")
    del boot
    script = a.script.read_bytes()
    require(b"SingleZIP v3" in script and b"kptools -u" not in script and script.count(b'of="$BLOCK"') == 2, "Unexpected installer source")
    created = False
    try:
        with zipfile.ZipFile(a.base) as old:
            require(old.testzip() is None and h(old.read("run31-Image")) == RUN31_SHA, "Base payload mismatch")
            with zipfile.ZipFile(a.output, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as new:
                created = True
                for item in old.infolist():
                    data = old.read(item)
                    if item.filename == "anykernel.sh":
                        data = script
                    elif item.filename == "banner":
                        data = b"PJX110 / Run31 SingleZIP v3\nExisting LKG: verify only. Stock: install only with local proof.\n"
                    new.writestr(item, data)
                new.writestr("stock-reference-Image", raw)
        with zipfile.ZipFile(a.output) as z:
            require(z.testzip() is None, "Output CRC failure")
            require(h(z.read("run31-Image")) == RUN31_SHA and h(z.read("stock-reference-Image")) == STOCK_RAW_SHA, "Output payload mismatch")
            require(z.read("anykernel.sh") == script, "Output installer mismatch")
            require(not any(n.lower().endswith((".img", ".ko", ".apk")) for n in z.namelist()), "Unexpected private image or binary")
    except BaseException:
        if created:
            a.output.unlink(missing_ok=True)
        raise
    print("PASS", a.output, a.output.stat().st_size, h(a.output.read_bytes()))

if __name__ == "__main__":
    main()
