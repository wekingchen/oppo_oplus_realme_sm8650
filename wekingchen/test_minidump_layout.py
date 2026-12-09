import os
import subprocess
import unittest
from pathlib import Path

class MinidumpLayoutTests(unittest.TestCase):
    def test_c_declaration_sizes_offsets(self):
        root = Path(__file__).parent / "staging"
        subprocess.run([os.environ.get("CC", "cc"), "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                        "-fsyntax-only", "-I", str(root), "-x", "c", "-"],
                       input='#include "pjx110-minidump-layout.h"\n', text=True, check=True)
