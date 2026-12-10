#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Read-only PJX110 boot v4 template and replacement-size rehearsal.
No boot image output, AVB rewrite, device access, or release authorization.
"""
import argparse
import gzip
import hashlib
import io
import json
import re
import struct
import zipfile
from pathlib import Path

PAGE = 4096
HEADER_V4 = 1584
STOCK_BOOT = "10021666724f7865aa2caefd06f3b20bf7d5b61446870ca48e10bed3248d858f"
STOCK_BOOT_BYTES = 201326592
STOCK_IMAGE = "1cbf9160d7b8f4aee65f209249ac389e8b23c2884384c4150e41857b569ff681"
STOCK_IMAGE_BYTES = 35904000
RELEASE = "6.1.157-android14-11-o-g00d81d97d759"
MAX_IMAGE = 64 * 1024 * 1024
EXPECTED_FILES = {"Image", "vmlinux.symvers", "kernel.config", "kernelrelease.txt",
                  "abi-targeted.json", "abi-regression.json", "abi-layout.json",
                  "module-trust.json", "config-drift.json", "temporary-boot-identity.json"}

def digest(data):
    return hashlib.sha256(data).hexdigest()

def align(n):
    return (n + PAGE - 1) // PAGE * PAGE

def checked_image(data):
    if len(data) < 64 or len(data) > MAX_IMAGE or data[56:60] != b"ARMd":
        raise ValueError("not a bounded raw ARM64 Image")
    return data

def unpack_kernel(data):
    if data.startswith(b"\x1f\x8b"):
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
            raw = stream.read(MAX_IMAGE + 1)
        return checked_image(raw), "gzip"
    return checked_image(data), "raw"

def parse_boot(data):
    if len(data) < PAGE or data[:8] != b"ANDROID!":
        raise ValueError("not Android boot")
    ksize, rsize, os_version, hsize = struct.unpack_from("<4I", data, 8)
    version = struct.unpack_from("<I", data, 40)[0]
    ssize = struct.unpack_from("<I", data, 1580)[0]
    if version != 4 or hsize != HEADER_V4 or not ksize or any(data[24:40]):
        raise ValueError("unsupported boot v4 header")
    if any(data[hsize:PAGE]):
        raise ValueError("unexpected header padding")
    ko = PAGE
    ro = ko + align(ksize)
    so = ro + align(rsize)
    end = so + align(ssize)
    if end > len(data):
        raise ValueError("truncated boot segments")
    for start, stop in ((ko+ksize, ro), (ro+rsize, so), (so+ssize, end)):
        if any(data[start:stop]):
            raise ValueError("unexpected segment padding")
    footer = None
    if data[-64:-60] == b"AVBf":
        _, major, minor, original, vo, vs, reserved = struct.unpack(">4sIIQQQ28s", data[-64:])
        if (major != 1 or any(reserved) or not vs or
            not end <= original <= vo or vo + vs > len(data)-64 or
            data[vo:vo+4] != b"AVB0"):
            raise ValueError("invalid AVB footer bounds")
        footer = {"major": major, "minor": minor, "original_image_bytes": original,
                  "vbmeta_offset": vo, "vbmeta_bytes": vs,
                  "vbmeta_sha256": digest(data[vo:vo+vs])}
    elif any(data[end:]):
        raise ValueError("unrecognized data beyond boot segments")
    raw, codec = unpack_kernel(data[ko:ko+ksize])
    return {"boot_bytes": len(data), "header_version": version, "header_bytes": hsize, "os_version_raw": os_version,
            "header_sha256": digest(data[:PAGE]), "kernel_codec": codec,
            "kernel_offset": ko, "kernel_bytes": ksize,
            "kernel_sha256": digest(data[ko:ko+ksize]),
            "raw_image_bytes": len(raw), "raw_image_sha256": digest(raw),
            "ramdisk_offset": ro, "ramdisk_bytes": rsize,
            "ramdisk_sha256": digest(data[ro:ro+rsize]),
            "boot_signature_offset": so, "boot_signature_bytes": ssize,
            "boot_signature_sha256": digest(data[so:so+ssize]),
            "aligned_payload_end": end, "avb_footer": footer}

def verify_archive(path, expected_sha):
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha):
        raise ValueError("expected artifact SHA256 required")
    blob = Path(path).read_bytes()
    if digest(blob) != expected_sha:
        raise ValueError("artifact ZIP SHA256 mismatch")
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        names = z.namelist()
        if len(names) != len(set(names)) or set(names) != EXPECTED_FILES | {"SHA256SUMS", "provenance.txt"}:
            raise ValueError("unexpected artifact members")
        if any(info.file_size > MAX_IMAGE for info in z.infolist()):
            raise ValueError("oversized artifact member")
        seen = set()
        for line in z.read("SHA256SUMS").decode("ascii").splitlines():
            parts = line.split()
            if len(parts) != 2:
                raise ValueError("invalid checksum line")
            h, n = parts
            if n not in EXPECTED_FILES or n in seen or digest(z.read(n)) != h:
                raise ValueError("artifact checksum mismatch: " + n)
            seen.add(n)
        if seen != EXPECTED_FILES:
            raise ValueError("missing artifact checksums")
        image = checked_image(z.read("Image"))
        meta = json.loads(z.read("temporary-boot-identity.json"))
        if (meta.get("kernelrelease") != RELEASE or meta.get("image_sha256") != digest(image)
                or meta.get("image_bytes") != len(image) or meta.get("flash_allowed") is not False
                or meta.get("temporary_boot_allowed") is not False):
            raise ValueError("diagnostic identity mismatch")
        off = meta["linux_banner_image_offset"]
        banner = meta["proc_version"].encode("ascii") + b"\n\0"
        if not isinstance(off, int) or off < 64 or image[off:off+len(banner)] != banner:
            raise ValueError("diagnostic banner mismatch")
        if z.read("kernelrelease.txt").decode("ascii").strip() != RELEASE:
            raise ValueError("wrong diagnostic release")
        return image, meta

def rehearse(template, image):
    checked_image(image)
    # Match original encoding; do not copy its signature onto changed data.
    encoded = gzip.compress(image, compresslevel=9, mtime=0) if template["kernel_codec"] == "gzip" else image
    raw, codec = unpack_kernel(encoded)
    if raw != image or codec != template["kernel_codec"]:
        raise ValueError("kernel encoding round-trip failed")
    end = PAGE + align(len(encoded)) + align(template["ramdisk_bytes"])
    limit = (template["avb_footer"]["original_image_bytes"]
             if template["avb_footer"] else template["boot_bytes"])
    return {"replacement_kernel_bytes": len(encoded),
            "replacement_kernel_sha256": digest(encoded),
            "replacement_ramdisk_offset": PAGE + align(len(encoded)),
            "unsigned_payload_bytes": end, "original_payload_budget_bytes": limit,
            "fits_original_payload_budget": end <= limit,
            "original_payload_delta_bytes": end - limit,
            "template_total_bytes": template["boot_bytes"],
            "fits_template_total_bytes": end <= template["boot_bytes"],
            "template_headroom_bytes": template["boot_bytes"] - end,
            "ramdisk_sha256_to_preserve": template["ramdisk_sha256"],
            "signature_reuse_allowed": False, "avb_verified": False,
            "boot_image_written": False, "temporary_boot_allowed": False,
            "flash_allowed": False}

def roundtrip_unsigned_payload(stock, image):
    """Construct only in memory; never reuse old AVB data or boot signature."""
    t = parse_boot(stock)
    plan = rehearse(t, image)
    if not plan["fits_template_total_bytes"]:
        raise ValueError("unsigned payload exceeds template total bytes")
    encoded = gzip.compress(image, compresslevel=9, mtime=0) if t["kernel_codec"] == "gzip" else image
    header = bytearray(stock[:PAGE])
    struct.pack_into("<I", header, 8, len(encoded))
    struct.pack_into("<I", header, 1580, 0)
    ramdisk = stock[t["ramdisk_offset"]:t["ramdisk_offset"]+t["ramdisk_bytes"]]
    payload = bytes(header) + encoded + bytes(align(len(encoded))-len(encoded))
    payload += ramdisk + bytes(align(len(ramdisk))-len(ramdisk))
    new = parse_boot(payload)
    old_header = bytearray(stock[:PAGE])
    new_header = bytearray(payload[:PAGE])
    for h in (old_header, new_header):
        h[8:12] = bytes(4)
        h[1580:1584] = bytes(4)
    if (old_header != new_header or new["raw_image_sha256"] != digest(image)
            or new["kernel_codec"] != t["kernel_codec"]
            or new["ramdisk_sha256"] != t["ramdisk_sha256"]
            or new["ramdisk_bytes"] != t["ramdisk_bytes"]
            or new["boot_signature_bytes"] or new["avb_footer"] is not None
            or len(payload) != plan["unsigned_payload_bytes"]):
        raise ValueError("unsigned in-memory round-trip failed")
    plan.update({"unsigned_roundtrip": "PASS", "unsigned_payload_sha256": digest(payload),
                 "header_preserved_except_kernel_and_signature_sizes": True,
                 "stock_avb_reused": False})
    return plan

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stock_boot", type=Path)
    p.add_argument("diagnostic_zip", type=Path)
    p.add_argument("--zip-sha256", required=True)
    a = p.parse_args()
    try:
        data = a.stock_boot.read_bytes()
        if len(data) != STOCK_BOOT_BYTES or digest(data) != STOCK_BOOT:
            raise ValueError("not the pinned original PJX110 stock boot")
        template = parse_boot(data)
        if (template["raw_image_bytes"] != STOCK_IMAGE_BYTES or
                template["raw_image_sha256"] != STOCK_IMAGE):
            raise ValueError("stock kernel hash mismatch")
        image, meta = verify_archive(a.diagnostic_zip, a.zip_sha256)
        report = {"template": template, "candidate_build_host": meta["build_host"],
                  "rehearsal": roundtrip_unsigned_payload(data, image),
                  "scope": "offline size and structure only; no signature or boot authorization"}
        print(json.dumps(report, indent=2))
        if not report["rehearsal"]["fits_original_payload_budget"]:
            p.exit(1, "BLOCKED: replacement exceeds original authenticated payload extent; "
                      "physical fit is not AVB or bootloader authorization\n")
    except (OSError, ValueError, TypeError, KeyError, zipfile.BadZipFile, struct.error) as exc:
        p.exit(1, f"BLOCKED: {exc}\n")

if __name__ == "__main__":
    main()
