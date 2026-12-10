import importlib.util
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("idle", Path(__file__).parent / "patches/restore-idle-tick-hook.py")
idle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(idle)

class IdleHookTests(unittest.TestCase):
    def fixture(self, root):
        for name,(old,_) in idle.EDITS.items():
            p=root/name
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(b"prefix\n"+old+b"\nsuffix\n")

    def test_real_call_and_export(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            self.fixture(root)
            idle.apply(root)
            for name,(_,new) in idle.EDITS.items():
                self.assertIn(new,(root/name).read_bytes())
            with self.assertRaises(ValueError):
                idle.apply(root)

    def test_failure_before_any_write(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            self.fixture(root)
            name=next(reversed(idle.EDITS))
            (root/name).write_bytes(b"changed upstream")
            first=next(iter(idle.EDITS))
            before=(root/first).read_bytes()
            with self.assertRaises(ValueError):
                idle.apply(root)
            self.assertEqual((root/first).read_bytes(),before)

if __name__ == "__main__":
    unittest.main()
