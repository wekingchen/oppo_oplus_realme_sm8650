"""Read-only single-ZIP reproduction control-flow fixture; no real device."""
import hashlib
import os
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

SCRIPT = Path(__file__).parent / "installer/run31-singlezip-verify.sh"
BANNER = "Linux version 6.1.157-android14-11-o-g00d81d97d759 (ace3pro@ace3pro-4d02162818eb-48477676399-1)"
def sha(b):
    return hashlib.sha256(b).hexdigest()

class SingleZipTests(unittest.TestCase):
    def run_case(self, scenario):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            raw=b"raw image fixture"; patched=b"patched kernel fixture"
            boot=b"full boot fixture"
            (root/"run31-Image").write_bytes(raw)
            (root/"block").write_bytes(boot)
            (root/"version").write_text(BANNER)
            (root/"bin").mkdir(); (root/"tmp").mkdir()
            def tool(name, body):
                p=root/"bin"/name
                p.write_text("#!/bin/sh\n"+body+"\n"); p.chmod(0o755)
            tool("id","echo 0")
            tool("getprop", """case "$1" in
sys.boot_completed) echo 1;;
ro.product.model) echo PJX110;;
ro.build.version.ota) echo PJX110_11.F.18_2180_202610152246;;
ro.boot.slot_suffix) echo _a;;
esac""")
            tool("blockdev",f"echo {len(boot)}")
            tool("dumpsys", "echo '    versionCode="+("999" if scenario=="manager" else "11307")+" minSdk=26'")
            apk=root/"base.apk"
            tool("pm",f"echo 'package:{apk}'")
            fake="""#!/bin/sh
case "$1" in
-l) printf 'version=0xe00\\narch=arm64\\n';;
-p) printf 'patched kernel fixture' > kernel;;
repack) cp boot-template.img new-boot.img;;
*) exit 1;;
esac
"""
            if scenario=="patch_fail": fake=fake.replace("printf 'patched kernel fixture' > kernel","exit 1")
            if scenario=="different": fake=fake.replace("cp boot-template.img new-boot.img","printf 'Xull boot fixture' > new-boot.img")
            if scenario=="kp_version": fake=fake.replace("0xe00","0xf00")
            with zipfile.ZipFile(apk,"w") as z:
                z.writestr("assets/kpimg",b"kpimg")
                z.writestr("lib/arm64-v8a/libkptools.so",fake)
            s=SCRIPT.read_text()
            substitutions={
                "BLOCK=/dev/block/by-name/boot_a":f"BLOCK={root/'block'}",
                "SIZE=201326592":f"SIZE={len(boot)}",
                "RAW_SIZE=36174336":f"RAW_SIZE={len(raw)}",
                "PATCHED_SIZE=36475488":f"PATCHED_SIZE={len(patched)}",
                "RAW_HASH=a7aaacb39f6111884ea4183c6a3d9aebcc440c6093a7fc433037dedd6a2065e9":f"RAW_HASH={sha(raw)}",
                ' /proc/version':f" {root/'version'}",
                '[ -b "$BLOCK" ]':'[ -f "$BLOCK" ]',
                "package:/data/app/*/base.apk":f"package:{apk}",
                "/data/local/tmp/pjx110-singlezip.XXXXXX":f"{root}/tmp/pjx110-singlezip.XXXXXX",
            }
            # SIZE=201326592 must occur exactly once.
            for a,b in substitutions.items():
                self.assertEqual(s.count(a),1,a)
                s=s.replace(a,b)
            self.assertNotIn('of="$BLOCK"',s)
            self.assertNotIn("/dev/block/",s)
            if scenario=="raw_hash": (root/"run31-Image").write_bytes(b"bad image fixture")
            p=root/"test.sh"; p.write_text(s)
            env=dict(os.environ,PATH=str(root/"bin")+":"+os.environ["PATH"])
            with (root/"ui.log").open("w") as log:
                env["OUTFD"]=str(log.fileno())
                r=subprocess.run(["/bin/sh",str(p)],cwd=root,env=env,pass_fds=(log.fileno(),),capture_output=True,text=True,timeout=20)
            self.assertEqual((root/"block").read_bytes(),boot)
            self.assertEqual(list((root/"tmp").iterdir()),[])
            for line in (root/"ui.log").read_text().splitlines():
                self.assertTrue(line.startswith("ui_print ") and len(line)>9,line)
            return r
    def test_reproduce(self):
        r=self.run_case("ok")
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertIn("REPRODUCTION PASS",r.stderr)
    def test_failure_never_writes(self):
        for scenario in ("manager","kp_version","patch_fail","different","raw_hash"):
            with self.subTest(scenario=scenario):
                r=self.run_case(scenario)
                self.assertNotEqual(r.returncode,0,r.stderr)
                self.assertNotIn("REPRODUCTION PASS",r.stderr)

if __name__=="__main__":
    unittest.main()
