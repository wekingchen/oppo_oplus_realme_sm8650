import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).parent
sys.path.insert(0,str(ROOT/"tools"))
import audit_module_trust as m

class ModuleTrustTests(unittest.TestCase):
    def test_exact_public_certificate(self):
        der=m.checked_pem()
        self.assertEqual(len(der),1357)
        self.assertEqual(m.digest(der),m.PIN)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"cert.pem"
            path.write_text(m.CERT.read_text().replace("MIIFST","MIIFSU",1))
            with self.assertRaises(ValueError):
                m.checked_pem(path)
            path.write_text(m.CERT.read_text()+"-----BEGIN PRIVATE KEY-----\n")
            with self.assertRaises(ValueError):
                m.checked_pem(path)

    def test_der_bounds(self):
        self.assertEqual(m.der_certificates(b"\x30\x01A\x30\x01B"),[b"\x30\x01A",b"\x30\x01B"])
        for b in (b"\x30\x05A",b"\x30\x80",b"\x30\x81\x01A",b"\x31\x01A"):
            with self.assertRaises(ValueError):
                m.der_certificates(b)

    def test_fixed_table_and_missing_protection(self):
        rows=sorted(m.REQUIRED)
        width=max(map(len,rows))+1
        raw=b"".join(n.encode().ljust(width,b"\0") for n in rows)
        records=[("d","table",0),("d","end",len(raw))]
        self.assertEqual(m.fixed_table(raw,records,"table"),rows)
        with self.assertRaises(ValueError):
            m.fixed_table(raw.replace(b"arc4_crypt",b"arc4\0crypt"),records,"table")

    def test_gates_fail_closed(self):
        cert=m.checked_pem()
        cfg="\n".join(["CONFIG_MODULE_SIG=y","CONFIG_MODULE_SIG_PROTECT=y",
            "CONFIG_SYSTEM_TRUSTED_KEYRING=y",'CONFIG_SYSTEM_TRUSTED_KEYS="certs/pjx110-stock-module.pem"'])
        rows=sorted(m.REQUIRED)
        pin=m.digest(("\n".join(rows)+"\n").encode())
        with patch.object(m,"image_region",return_value=cert),patch.object(m,"fixed_table",return_value=rows),patch.object(m,"PROTECTED_PIN",pin),patch.object(m,"UNPROTECTED_PIN",pin):
            self.assertEqual(m.check_regions(b"",[],cfg)["module_trust_gate"],"PASS")
            r=m.check_regions(b"",[],cfg.replace("CONFIG_MODULE_SIG_PROTECT=y",""))
            self.assertEqual(r["module_trust_gate"],"BLOCKED")
        with patch.object(m,"image_region",return_value=b"\x30\x01A"),patch.object(m,"fixed_table",return_value=rows),patch.object(m,"PROTECTED_PIN",pin),patch.object(m,"UNPROTECTED_PIN",pin):
            self.assertEqual(m.check_regions(b"",[],cfg)["module_trust_gate"],"BLOCKED")

    def test_allowed_list_drift_is_blocked_even_with_required_subset(self):
        cert=m.checked_pem()
        rows=sorted(m.REQUIRED)
        pin=m.digest(("\n".join(rows)+"\n").encode())
        cfg="\n".join(["CONFIG_MODULE_SIG=y","CONFIG_MODULE_SIG_PROTECT=y",
            "CONFIG_SYSTEM_TRUSTED_KEYRING=y",'CONFIG_SYSTEM_TRUSTED_KEYS="certs/pjx110-stock-module.pem"'])
        with patch.object(m,"image_region",return_value=cert),patch.object(m,"fixed_table",side_effect=[rows,sorted(rows+["unexpected"])]),patch.object(m,"PROTECTED_PIN",pin),patch.object(m,"UNPROTECTED_PIN",pin):
            r=m.check_regions(b"",[],cfg)
            self.assertEqual(r["module_trust_gate"],"BLOCKED")
            self.assertIn("audited candidate GKI allowed import table changed",r["issues"])
