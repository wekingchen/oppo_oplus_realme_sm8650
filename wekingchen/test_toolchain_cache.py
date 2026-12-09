import hashlib
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT=Path(__file__).parent/"ci/fetch-toolchain.sh"

class ToolchainCacheTests(unittest.TestCase):
    def run_case(self, body):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"archive.zip"
            h=hashlib.sha256(b"valid").hexdigest()
            return subprocess.run(["bash","-c",'source "$1"; dst="$2"; expected="$3"; '+body,
                                   "test",str(SCRIPT),str(p),h],capture_output=True,text=True)
    def test_verified_cache_skips_network(self):
        r=self.run_case('printf valid > "$dst"; curl() { return 1; }; ensure_archive "$dst" "$expected" https://invalid.example')
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertIn("Verified cached archive",r.stdout)
    def test_bad_cache_replaced_with_verified_download(self):
        r=self.run_case('printf invalid > "$dst"; curl() { printf valid > "${@: -1}"; }; ensure_archive "$dst" "$expected" https://invalid.example; test "$(cat "$dst")" = valid')
        self.assertEqual(r.returncode,0,r.stderr)
    def test_bad_download_rejected(self):
        r=self.run_case('curl() { printf invalid > "${@: -1}"; }; if ensure_archive "$dst" "$expected" https://invalid.example; then exit 1; fi; test ! -e "$dst"; test -z "$(find "$(dirname "$dst")" -name "*.partial.*" -print)"')
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertIn("checksum mismatch",r.stderr)
