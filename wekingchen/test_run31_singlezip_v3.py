"""Exercise actual shell control flow using synthetic images and fake APatch tools."""
import hashlib
import os
import struct
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

SCRIPT=Path(__file__).parent/"installer/run31-singlezip-v3.sh"
BANNER="Linux version 6.1.157-android14-11-o-g00d81d97d759 (ace3pro@ace3pro-4d02162818eb-48477676399-1)"
STOCK_BANNER="Linux version 6.1.157-android14-11-o-g00d81d97d759 (build-user@build-host)"
TOTAL=16384
RAW=b"raw Run31 fixture"
STOCK_RAW=b"raw stock fixture"
PATCHED=b"R"*4300
STOCK_PATCHED=b"S"*4000
META=b"AVB0"+bytes(2492)
def sha(b):
    return hashlib.sha256(b).hexdigest()
def image(k):
    end=4096+(len(k)+4095)//4096*4096
    b=bytearray(TOTAL)
    b[:8]=b"ANDROID!"
    for o,v in ((8,len(k)),(16,469762474),(20,1584),(40,4)):
        struct.pack_into("<I",b,o,v)
    b[4096:4096+len(k)]=k
    b[end:end+len(META)]=META
    b[-64:]=struct.pack(">4sIIQQQ28s",b"AVBf",1,0,end,end,len(META),bytes(28))
    return bytes(b)
STOCK=image(STOCK_PATCHED)
LKG=image(PATCHED)

class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.r=Path(self.t.name)
        r=self.r
        for n in ("bin","tmp"): (r/n).mkdir()
        for n,b in (("run31-Image",RAW),("stock-reference-Image",STOCK_RAW),("stock-patched",STOCK_PATCHED),("patched",PATCHED),("lkg",LKG),("block",LKG)):
            (r/n).write_bytes(b)
        (r/"version").write_text(BANNER)
        (r/"bootconfig").write_text('androidboot.verifiedbootstate = "orange"\n')
        (r/"cmdline").write_text("")
        self.tool("id","echo 0")
        self.tool("stat","echo 0:700")
        self.tool("getprop",'''case "$1" in
sys.boot_completed) echo 1;;
ro.product.model) echo PJX110;;
ro.build.version.ota) echo PJX110_11.F.18_2180_202610152246;;
ro.boot.slot_suffix) echo _a;;
ro.boot.verifiedbootstate) echo orange;;
esac''')
        self.tool("blockdev",f"echo {TOTAL}")
        self.tool("dumpsys","echo '    versionCode=11307 minSdk=26'")
        self.tool("pm",f"echo 'package:{r}/base.apk'")
        self.tool("dd",'''if [ "$1" = if=new-boot.img ] && [ "$2" = "of=$FIXTURE/block" ] && [ -f "$FIXTURE/write-fail" ]; then
    # Simulate a partial write then a failure.
    printf 'bad' > "$FIXTURE/block"
    exit 1
fi
if [ "$1" = if=new-boot.img ] && [ "$2" = "of=$FIXTURE/block" ] && [ -f "$FIXTURE/readback-fail" ]; then
    printf 'bad' > "$FIXTURE/block"
    exit 0
fi
exec /usr/bin/dd "$@"''')
        self.fake='''#!/bin/sh
set -eu
case "$1" in
-l) printf 'version=0xe00\\narch=arm64\\n';;
unpacknolog) cp "$FIXTURE/stock-patched" kernel;;
-u) exit 99;;
-p)
  if [ "$3" = "$FIXTURE/stock-reference-Image" ]; then
    cp "$FIXTURE/stock-patched" stock-reproduced
    if [ -f "$FIXTURE/auth-diff" ]; then printf X >> stock-reproduced; fi
  else
    cp "$FIXTURE/patched" kernel
  fi;;
repack)
  cp "$FIXTURE/lkg" new-boot.img
  if [ -f "$FIXTURE/output-diff" ]; then printf X | dd of=new-boot.img bs=1 seek=100 conv=notrunc 2>/dev/null; fi;;
*) exit 1;;
esac
'''
        self.apk()
        s=SCRIPT.read_text()
        replacements={
            "BLOCK=/dev/block/by-name/boot_a":f"BLOCK={r/'block'}",
            "STATE=/data/adb/pjx110-run31-singlezip-v2":f"STATE={r/'state'}",
            "SIZE=201326592":f"SIZE={TOTAL}",
            "RAW_SIZE=36174336":f"RAW_SIZE={len(RAW)}",
            "PATCHED_SIZE=36475488":f"PATCHED_SIZE={len(PATCHED)}",
            "STOCK_SIZE=36205152":f"STOCK_SIZE={len(STOCK_PATCHED)}",
            "STOCK_RAW_SIZE=35904000":f"STOCK_RAW_SIZE={len(STOCK_RAW)}",
            "STOCK_RAW_HASH=1cbf9160d7b8f4aee65f209249ac389e8b23c2884384c4150e41857b569ff681":f"STOCK_RAW_HASH={sha(STOCK_RAW)}",
            "RAW_HASH=a7aaacb39f6111884ea4183c6a3d9aebcc440c6093a7fc433037dedd6a2065e9":f"RAW_HASH={sha(RAW)}",
            "META_HASH=87bfc36292750103a596bf8073b2d1f6a79872f80ad80cddfb059c0d577cd97c":f"META_HASH={sha(META)}",
            "BOOTCONFIG=/proc/bootconfig":f"BOOTCONFIG={r/'bootconfig'}",
            "CMDLINE=/proc/cmdline":f"CMDLINE={r/'cmdline'}",
            ' /proc/version':f" {r/'version'}",
            '[ -b "$BLOCK" ]':'[ -f "$BLOCK" ]',
            "package:/data/app/*/base.apk":f"package:{r}/base.apk",
            "/data/local/tmp/pjx110-singlezip.XXXXXX":f"{r}/tmp/pjx110-singlezip.XXXXXX",
        }
        for a,b in replacements.items():
            self.assertEqual(s.count(a),2 if a==' /proc/version' else 1,a)
            s=s.replace(a,b)
        self.assertNotIn("/dev/block/",s)
        self.assertEqual(s.count('of="$BLOCK"'),2)
        (r/"run.sh").write_text(s)
    def tool(self,n,b):
        p=self.r/"bin"/n
        p.write_text("#!/bin/sh\n"+b+"\n")
        p.chmod(0o755)
    def apk(self):
        with zipfile.ZipFile(self.r/"base.apk","w") as z:
            z.writestr("assets/kpimg",b"kpimg")
            z.writestr("lib/arm64-v8a/libkptools.so",self.fake)
    def run_installer(self):
        r=self.r
        env=dict(os.environ,PATH=str(r/"bin")+":"+os.environ["PATH"],FIXTURE=str(r))
        with (r/"ui.log").open("w") as log:
            env["OUTFD"]=str(log.fileno())
            p=subprocess.run(["/bin/sh",str(r/"run.sh")],cwd=r,env=env,pass_fds=(log.fileno(),),capture_output=True,text=True,timeout=20)
        self.assertEqual(list((r/"tmp").iterdir()),[])
        self.assertFalse((r/"state/lock").exists())
        for line in (r/"ui.log").read_text().splitlines():
            self.assertTrue(line.startswith("ui_print ") and len(line)>9,line)
        return p
    def seed(self):
        p=self.run_installer()
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertIn("NO-OP PASS",p.stderr)
        self.assertEqual((self.r/"block").read_bytes(),LKG)
        self.assertTrue((self.r/"state/lkg-proof").is_file())
        self.assertFalse((self.r/"state/original-boot.img").exists())
    def stock(self):
        (self.r/"version").write_text(STOCK_BANNER)
        (self.r/"block").write_bytes(STOCK)
    def test_noop_then_install(self):
        self.seed()
        self.seed()
        self.stock()
        p=self.run_installer()
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertIn("INSTALL PASS",p.stderr)
        self.assertEqual((self.r/"block").read_bytes(),LKG)
        self.assertEqual((self.r/"state/original-boot.img").read_bytes(),STOCK)
    def test_missing_proof(self):
        self.stock()
        p=self.run_installer()
        self.assertNotEqual(p.returncode,0,p.stderr)
        self.assertIn("proof missing",p.stderr)
        self.assertEqual((self.r/"block").read_bytes(),STOCK)
    def test_auth_diff(self):
        self.seed(); self.stock()
        (self.r/"auth-diff").touch()
        p=self.run_installer()
        self.assertNotEqual(p.returncode,0,p.stderr)
        self.assertIn("authentication or extras differ",p.stderr)
        self.assertEqual((self.r/"block").read_bytes(),STOCK)
    def test_reference_corruption(self):
        self.seed(); self.stock()
        (self.r/"stock-reference-Image").write_bytes(b"wrong")
        p=self.run_installer()
        self.assertNotEqual(p.returncode,0,p.stderr)
        self.assertIn("reference Image mismatch",p.stderr)
        self.assertEqual((self.r/"block").read_bytes(),STOCK)
    def test_missing_reference(self):
        self.seed(); self.stock()
        (self.r/"stock-reference-Image").unlink()
        p=self.run_installer()
        self.assertNotEqual(p.returncode,0,p.stderr)
        self.assertIn("Missing original firmware reference",p.stderr)
        self.assertEqual((self.r/"block").read_bytes(),STOCK)
    def test_candidate_diff(self):
        self.seed(); self.stock()
        (self.r/"output-diff").touch()
        p=self.run_installer()
        self.assertNotEqual(p.returncode,0,p.stderr)
        self.assertIn("differ from verified local LKG",p.stderr)
        self.assertEqual((self.r/"block").read_bytes(),STOCK)
    def test_locked(self):
        self.seed(); self.stock()
        (self.r/"bootconfig").write_text('androidboot.flash.locked = "1"\n')
        p=self.run_installer()
        self.assertNotEqual(p.returncode,0,p.stderr)
        self.assertEqual((self.r/"block").read_bytes(),STOCK)
    def test_backup_conflict(self):
        self.seed(); self.stock()
        (self.r/"state/original-boot.img").write_bytes(b"keep")
        p=self.run_installer()
        self.assertNotEqual(p.returncode,0,p.stderr)
        self.assertEqual((self.r/"state/original-boot.img").read_bytes(),b"keep")
        self.assertEqual((self.r/"block").read_bytes(),STOCK)
    def test_rollback(self):
        self.seed()
        for failure in ("write-fail","readback-fail"):
            with self.subTest(failure=failure):
                self.stock(); (self.r/failure).touch()
                p=self.run_installer()
                self.assertNotEqual(p.returncode,0,p.stderr)
                self.assertIn("ROLLBACK PASS",p.stderr)
                self.assertEqual((self.r/"block").read_bytes(),STOCK)
                self.assertEqual((self.r/"state/original-boot.img").read_bytes(),STOCK)
                (self.r/failure).unlink()

if __name__=="__main__":
    unittest.main()
