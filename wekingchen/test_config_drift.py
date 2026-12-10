import unittest
from unittest.mock import patch
from audit_config_drift import parse, fingerprint, inspect, inspect_full, FULL_DELTA

class ConfigDriftTests(unittest.TestCase):
    def test_normalized_and_strict(self):
        a=parse("CONFIG_A=y\n# CONFIG_B is not set\n")
        b=parse("# header\nCONFIG_B=n\nCONFIG_A=y\n")
        self.assertEqual(fingerprint(a),fingerprint(b))
        with self.assertRaises(ValueError): parse("CONFIG_A=y\nCONFIG_A=n")
        baseline={"candidate_normalized_sha256":fingerprint(a),"candidate_config_entries":2,"stock_normalized_sha256":fingerprint(a),"categories":{}}
        self.assertEqual(inspect(b,baseline,a)["config_drift_gate"],"PASS")
        self.assertEqual(inspect({"CONFIG_A":"y","CONFIG_B":"y"},baseline)["config_drift_gate"],"BLOCKED")
        self.assertFalse(inspect(a,baseline)["flash_allowed"])
    def test_stock_categories_must_match(self):
        stock={"CONFIG_A":"n"}; candidate={"CONFIG_A":"y"}
        base={"candidate_normalized_sha256":fingerprint(candidate),"candidate_config_entries":1,"stock_normalized_sha256":fingerprint(stock),"categories":{"feature":["A"]}}
        self.assertEqual(inspect(candidate,base,stock)["config_drift_gate"],"PASS")
        base["categories"]={}
        self.assertEqual(inspect(candidate,base,stock)["config_drift_gate"],"BLOCKED")

    def test_real_mixed_case_disabled_options(self):
        names=["SCSI_DC395x","SND_SOC_PCM512x_I2C","SND_SOC_PCM512x_SPI",
               "LEDS_LM355x","CRYPTO_DEV_QAT_DH895xCC","CRYPTO_DEV_QAT_DH895xCCVF"]
        disabled=parse("\n".join("# CONFIG_"+n+" is not set" for n in names))
        explicit=parse("\n".join("CONFIG_"+n+"=n" for n in names))
        self.assertEqual(len(disabled),6)
        self.assertEqual(disabled,explicit)
        base={"candidate_normalized_sha256":fingerprint(explicit),
              "candidate_config_entries":6,"categories":{}}
        self.assertEqual(inspect(disabled,base)["config_drift_gate"],"PASS")
        changed=dict(disabled)
        changed["CONFIG_SCSI_DC395x"]="y"
        self.assertEqual(inspect(changed,base)["config_drift_gate"],"BLOCKED")
        del changed["CONFIG_SCSI_DC395x"]
        self.assertEqual(inspect(changed,base)["config_drift_gate"],"BLOCKED")
        with self.assertRaises(ValueError):
            parse("# CONFIG_SCSI_DC395x is not set\nCONFIG_SCSI_DC395x=y")

    def test_malformed_option_is_not_silently_ignored(self):
        for line in ["CONFIG_BAD-NAME=y","# CONFIG_Bad-Name is not set",
                     "# CONFIG_BadName is not unset","CONFIG_MissingEquals"]:
            with self.subTest(line=line),self.assertRaises(ValueError):
                parse("CONFIG_A=y\n"+line)

    def test_full_profile_strict_delta(self):
        base_config = {"CONFIG_MODVERSIONS":"y","CONFIG_SLIM_SCHED":"y"}
        for k,(before,after) in FULL_DELTA.items():
            if before is not None:
                base_config[k] = before
        full = dict(base_config)
        for k,(before,after) in FULL_DELTA.items():
            full[k] = after
        baseline = {"candidate_normalized_sha256": fingerprint(base_config),
                    "candidate_config_entries":len(base_config),"categories":{}}
        with patch("audit_config_drift.FULL_SHA256",fingerprint(full)):
            report = inspect_full(full,baseline)
            self.assertEqual(report["config_drift_gate"],"PASS")
            self.assertFalse(report["temporary_boot_allowed"])
            self.assertFalse(report["flash_allowed"])
            self.assertEqual(report["stock_scheduler_gate"],"BLOCKED")
            for key in full:
                modified = dict(full)
                modified[key] = "m"
                self.assertEqual(inspect_full(modified,baseline)["config_drift_gate"],"BLOCKED")
                del modified[key]
                self.assertEqual(inspect_full(modified,baseline)["config_drift_gate"],"BLOCKED")
            self.assertEqual(inspect_full(dict(full,CONFIG_UNPLANNED="y"),baseline)["config_drift_gate"],"BLOCKED")
        self.assertEqual(inspect_full(full,baseline)["config_drift_gate"],"BLOCKED")
