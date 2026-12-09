import unittest
from audit_config_drift import parse, fingerprint, inspect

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
