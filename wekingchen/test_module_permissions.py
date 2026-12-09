import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent/"tools"))
from audit_module_permissions import evaluate

class PermissionTests(unittest.TestCase):
    def test_namespace_and_gki_checks(self):
        mods={"client":({"shared","core"},{},{"license":["GPL"],"import_ns":["NS"]}),
              "provider":(set(),{"shared":("EXPORT_SYMBOL_GPL","")},{"license":["GPL v2"]})}
        args=(mods,set(mods),{"provider"},{"core":("EXPORT_SYMBOL","NS")},{"shared"},{"shared"})
        r=evaluate(*args)
        self.assertEqual(r["permission_gate"],"PASS")
        self.assertEqual(r["counts"],{"namespace_imports":1,"gpl_imports":1,"unsigned_to_signed_imports":1})
        self.assertFalse(r["flash_allowed"])
        r=evaluate(*args[:-1],set())
        self.assertEqual(r["permission_gate"],"BLOCKED")
        mods["client"][2]["import_ns"]=[]
        self.assertIn(["client","core","missing namespace","NS"],evaluate(*args)["issues"])
    def test_unsigned_protected_and_non_gpl(self):
        mods={"p":(set(),{"s":("EXPORT_SYMBOL","")},{"license":["Proprietary"]})}
        r=evaluate(mods,{"p"},set(),{},{"s"},set())
        self.assertEqual(r["permission_gate"],"BLOCKED")
        self.assertIn(["p","s","unsigned protected export"],r["issues"])
