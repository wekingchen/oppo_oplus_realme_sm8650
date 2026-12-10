import importlib.util
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("scx_task", Path(__file__).parent / "patches/restore-scx-task-hooks.py")
port = importlib.util.module_from_spec(spec)
spec.loader.exec_module(port)

class SCXTaskTests(unittest.TestCase):
    def fixture(self, root):
        for name, edits in port.EDITS.items():
            p = root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"\n".join(old for old, _ in edits))

    def test_applies_and_refuses_reapply(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            self.fixture(root)
            port.apply(root)
            for name, edits in port.EDITS.items():
                for _, new in edits:
                    self.assertIn(new, (root / name).read_bytes())
            with self.assertRaises(ValueError):
                port.apply(root)

    def test_missing_anchor_is_atomic(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            self.fixture(root)
            last = root / next(reversed(port.EDITS))
            last.write_bytes(b"wrong")
            first = root / next(iter(port.EDITS))
            before = first.read_bytes()
            with self.assertRaises(ValueError):
                port.apply(root)
            self.assertEqual(first.read_bytes(), before)
