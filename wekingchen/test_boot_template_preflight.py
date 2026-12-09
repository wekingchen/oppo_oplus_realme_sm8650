import gzip
import hashlib
import json
import struct
import tempfile
import unittest
import zipfile
from pathlib import Path
from tools import boot_template_preflight as p

def raw_image(extra=b""):
    return bytes(56)+b"ARMd"+bytes(4)+extra

def fixture(kernel, ramdisk=b"ramdisk", signature=b"sig", footer=False):
    h=bytearray(p.PAGE)
    h[:8]=b"ANDROID!"
    struct.pack_into("<4I",h,8,len(kernel),len(ramdisk),0,p.HEADER_V4)
    struct.pack_into("<I",h,40,4)
    struct.pack_into("<I",h,1580,len(signature))
    def pad(x):
        return x+bytes(p.align(len(x))-len(x))
    data=bytes(h)+pad(kernel)+pad(ramdisk)+pad(signature)
    if footer:
        v=b"AVB0"+bytes(252)
        data+=v+bytes(p.PAGE-len(v)-64)+struct.pack(
            ">4sIIQQQ28s",b"AVBf",1,0,len(data),len(data),len(v),bytes(28))
    return data

class BootTemplateTests(unittest.TestCase):
    def test_raw_and_gzip_roundtrip_preserve_ramdisk(self):
        raw=raw_image(b"stock")
        for k in (raw,gzip.compress(raw)):
            t=p.parse_boot(fixture(k,footer=True))
            self.assertEqual(t["raw_image_sha256"],p.digest(raw))
            self.assertEqual(t["ramdisk_sha256"],p.digest(b"ramdisk"))
            self.assertEqual(t["boot_signature_bytes"],3)
            self.assertIsNotNone(t["avb_footer"])
            r=p.rehearse(t,raw_image(b"candidate"))
            self.assertEqual(r["ramdisk_sha256_to_preserve"],t["ramdisk_sha256"])
            self.assertTrue(r["fits_original_payload_budget"])
            for key in ("boot_image_written","signature_reuse_allowed","avb_verified",
                        "temporary_boot_allowed","flash_allowed"):
                self.assertFalse(r[key])

    def test_header_bounds_padding_and_footer_fail_closed(self):
        base=fixture(raw_image(),footer=True)
        for off,value in ((40,3),(20,1580),(8,0xffffffff),(24,1)):
            d=bytearray(base)
            struct.pack_into("<I",d,off,value)
            with self.assertRaises(ValueError):
                p.parse_boot(d)
        d=bytearray(base)
        d[p.PAGE+64]=1
        with self.assertRaises(ValueError):
            p.parse_boot(d)
        d=bytearray(base)
        struct.pack_into(">Q",d,len(d)-64+20,len(d))
        with self.assertRaises(ValueError):
            p.parse_boot(d)
        with self.assertRaises(ValueError):
            p.parse_boot(fixture(raw_image())+b"unknown")
        with self.assertRaises(ValueError):
            p.parse_boot(fixture(b"not-arm64"))

    def test_zero_ramdisk_and_signature(self):
        t=p.parse_boot(fixture(raw_image(),b"",b""))
        self.assertEqual(t["ramdisk_bytes"],0)
        self.assertEqual(t["boot_signature_bytes"],0)
        self.assertIsNone(t["avb_footer"])

    def test_payload_budget_overflow(self):
        t=p.parse_boot(fixture(raw_image(),footer=True))
        self.assertFalse(p.rehearse(t,raw_image(bytes(65536)))["fits_original_payload_budget"])

    def test_archive_integrity_identity_and_checksum_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/"test.zip"
            banner="Linux version "+p.RELEASE+" (ace3pro@fixture) #1 SMP"
            raw=raw_image(banner.encode()+b"\n\0")
            meta={"kernelrelease":p.RELEASE,"image_sha256":p.digest(raw),
                  "image_bytes":len(raw),"flash_allowed":False,"temporary_boot_allowed":False,
                  "linux_banner_image_offset":64,"proc_version":banner,"build_host":"fixture"}
            entries={n:b"{}" for n in p.EXPECTED_FILES}
            entries.update({"Image":raw,"kernelrelease.txt":p.RELEASE.encode(),
                            "temporary-boot-identity.json":json.dumps(meta).encode()})
            def write(entries, omit=None, override=None):
                with zipfile.ZipFile(f,"w") as z:
                    for n,data in entries.items():
                        z.writestr(n,data)
                    z.writestr("provenance.txt","fixture")
                    z.writestr("SHA256SUMS","\n".join(
                        (override if override and n=="Image" else p.digest(data))+"  "+n
                        for n,data in entries.items() if n!=omit))
                return hashlib.sha256(f.read_bytes()).hexdigest()
            sha=write(entries)
            self.assertEqual(p.verify_archive(f,sha)[0],raw)
            with self.assertRaises(ValueError):
                p.verify_archive(f,"0"*64)
            for sha in (write(entries,omit="Image"),):
                with self.assertRaises(ValueError):
                    p.verify_archive(f,sha)
            sha=write(entries,override="0"*64)
            with self.assertRaises(ValueError):
                p.verify_archive(f,sha)
            meta["linux_banner_image_offset"]=65
            entries["temporary-boot-identity.json"]=json.dumps(meta).encode()
            sha=write(entries)
            with self.assertRaises(ValueError):
                p.verify_archive(f,sha)

    def test_unsigned_roundtrip_keeps_header_and_ramdisk_not_old_signature(self):
        for kernel in (raw_image(b"old"),gzip.compress(raw_image(b"old"))):
            stock=fixture(kernel,footer=True)
            result=p.roundtrip_unsigned_payload(stock,raw_image(b"new"))
            self.assertEqual(result["unsigned_roundtrip"],"PASS")
            self.assertTrue(result["header_preserved_except_kernel_and_signature_sizes"])
            self.assertFalse(result["stock_avb_reused"])
            self.assertFalse(result["boot_image_written"])
            self.assertFalse(result["temporary_boot_allowed"])

    def test_authenticated_extent_is_not_template_total_size(self):
        stock=fixture(raw_image(),signature=b"",footer=True)
        t=p.parse_boot(stock)
        self.assertGreater(t["boot_bytes"],t["avb_footer"]["original_image_bytes"])
        plan=p.rehearse(t,raw_image(bytes(4096)))
        self.assertFalse(plan["fits_original_payload_budget"])
        self.assertTrue(plan["fits_template_total_bytes"])
        self.assertEqual(plan["original_payload_delta_bytes"],4096)
        self.assertFalse(plan["avb_verified"])
        self.assertFalse(plan["flash_allowed"])
