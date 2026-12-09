import json
import tempfile
import unittest
from pathlib import Path
from audit_abi import inspect

class TestGate(unittest.TestCase):
    def test_pass_and_block(self):
        baseline = json.loads((Path(__file__).parent / "abi/pjx110-157.json").read_text())
        with tempfile.TemporaryDirectory() as t:
            p = Path(t)
            (p / "kernel.config").write_text("\n".join(f"{k}={v}" for k,v in baseline["config"].items() if v == "y"))
            (p / "kernelrelease.txt").write_text(baseline["kernelrelease"])
            rows = [f"{crc}\t{name}\tvmlinux\tEXPORT_SYMBOL" for module in baseline["modules"].values() for name, crc in module.items()]
            (p / "vmlinux.symvers").write_text("\n".join(rows))
            self.assertEqual(inspect(p, baseline)["targeted_gate"], "PASS")
            self.assertFalse(inspect(p, baseline)["flash_allowed"])
            (p / "vmlinux.symvers").write_text("\n".join(rows[1:]))
            self.assertEqual(inspect(p, baseline)["targeted_gate"], "BLOCKED")
            (p / "vmlinux.symvers").write_text("\n".join(rows).replace("0xcb6a4c44", "0x00000001"))
            self.assertTrue(inspect(p, baseline)["crc_mismatches"])
            (p / "vmlinux.symvers").write_text("\n".join(rows))
            (p / "kernelrelease.txt").write_text("6.1.157")
            self.assertEqual(inspect(p, baseline)["targeted_gate"], "BLOCKED")
    def test_symbol_pass_does_not_allow_scheduler_config_mismatch(self):
        baseline = json.loads((Path(__file__).parent / "abi/pjx110-157.json").read_text())
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)
            cfg={**baseline["config"],"CONFIG_HMBIRD_SCHED":"n","CONFIG_SLIM_SCHED":"y"}
            (p/"kernel.config").write_text("\n".join(f"{k}={v}" for k,v in cfg.items() if v=="y"))
            (p/"kernelrelease.txt").write_text(baseline["kernelrelease"])
            rows=[f"{crc}\t{name}\tvmlinux\tEXPORT_SYMBOL_GPL" for s in baseline["modules"].values() for name,crc in s.items()]
            (p/"vmlinux.symvers").write_text("\n".join(rows))
            r=inspect(p,baseline)
            self.assertEqual(r["symbol_gate"],"PASS")
            self.assertEqual(r["matched_symbol_count"],16)
            self.assertEqual(r["config_gate"],"BLOCKED")
            self.assertEqual(r["targeted_gate"],"BLOCKED")
            self.assertFalse(r["flash_allowed"])
            (p/"vmlinux.symvers").write_text("\n".join(rows+[rows[0]]))
            with self.assertRaises(ValueError):
                inspect(p,baseline)

if __name__ == "__main__":
    unittest.main()
