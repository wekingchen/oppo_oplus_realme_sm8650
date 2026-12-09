import hashlib
import tempfile
import unittest
from pathlib import Path
from audit_regression import inspect

class RegressionTests(unittest.TestCase):
    def test_fingerprint_and_additions(self):
        row = "0x12345678\ta\tvmlinux\tEXPORT_SYMBOL\n"
        baseline = {"reference_run":1,"reference_count":1,"reference_sha256":hashlib.sha256(row.encode()).hexdigest(),"planned_new_exports":["b"]}
        extra = "0x87654321\tb\tvmlinux\tEXPORT_SYMBOL_GPL\n"
        with tempfile.TemporaryDirectory() as t:
            p = Path(t)/"symvers"
            p.write_text(extra + row)
            self.assertEqual(inspect(p,baseline)["regression_gate"],"PASS")
            p.write_text(extra + row.replace("0x12345678","0x12345679"))
            self.assertEqual(inspect(p,baseline)["regression_gate"],"BLOCKED")
            p.write_text(row)
            self.assertEqual(inspect(p,baseline)["missing_planned_exports"],["b"])
            p.write_text(extra + row + row.replace("\ta\t","\tc\t"))
            self.assertEqual(inspect(p,baseline)["regression_gate"],"BLOCKED")
            p.write_text(extra + row + row)
            with self.assertRaises(ValueError):
                inspect(p,baseline)

    def test_planned_crc_is_required_when_declared(self):
        row = "0x12345678\ta\tvmlinux\tEXPORT_SYMBOL\n"
        baseline = {"reference_run":1,"reference_count":1,"reference_sha256":hashlib.sha256(row.encode()).hexdigest(),
                    "planned_new_exports":["b"],"planned_expected_crcs":{"b":"0x87654321"}}
        with tempfile.TemporaryDirectory() as t:
            p = Path(t)/"symvers"
            p.write_text(row + "0x87654321\tb\tvmlinux\tEXPORT_SYMBOL_GPL\n")
            self.assertEqual(inspect(p,baseline)["regression_gate"],"PASS")
            p.write_text(row + "0x87654322\tb\tvmlinux\tEXPORT_SYMBOL_GPL\n")
            r=inspect(p,baseline)
            self.assertEqual(r["regression_gate"],"BLOCKED")
            self.assertEqual(r["planned_crc_mismatches"]["b"]["actual"],"0x87654322")
