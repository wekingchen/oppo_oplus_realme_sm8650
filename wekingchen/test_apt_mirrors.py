import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parent / "ci/install-deps.sh"

class AptMirrorTests(unittest.TestCase):
    def run_shell(self, body):
        with tempfile.TemporaryDirectory() as t:
            return subprocess.run(
                ["bash", "-c", 'source "$1"; source_file="$2/ubuntu.list"; ' + body,
                 "test", str(SCRIPT), t], capture_output=True, text=True)

    def test_signed_sources(self):
        r = self.run_shell('write_sources "$source_file" https://archive.ubuntu.com/ubuntu; cat "$source_file"')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(r.stdout.splitlines()), 3)
        self.assertIn("noble-security", r.stdout)
        self.assertIn("noble-updates", r.stdout)
        self.assertEqual(r.stdout.count("signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg"), 3)
        self.assertNotIn("mirror+file", r.stdout)

    def test_unexpected_mirror_rejected(self):
        r = self.run_shell('write_sources "$source_file" https://invalid.example/ubuntu')
        self.assertNotEqual(r.returncode, 0)

    def test_primary_timeout_switches_mirror(self):
        r = self.run_shell('update_indexes() { grep -q "https://us.archive.ubuntu.com/" "$source_file"; }; download_packages() { return 0; }; prepare_downloads')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("APT_MIRROR=https://archive.ubuntu.com/ubuntu", r.stdout)
        self.assertIn("APT_MIRROR=https://us.archive.ubuntu.com/ubuntu", r.stdout)

    def test_download_failure_switches_mirror(self):
        r = self.run_shell('update_indexes() { return 0; }; download_packages() { grep -q "https://us.archive.ubuntu.com/" "$source_file"; }; prepare_downloads')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("package download failed", r.stdout)

    def test_both_fail_closed(self):
        r = self.run_shell('update_indexes() { return 124; }; download_packages() { echo UNEXPECTED_DOWNLOAD; }; prepare_downloads')
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("UNEXPECTED_DOWNLOAD", r.stdout)
        self.assertIn("Both official Ubuntu mirrors failed", r.stderr)

    def test_primary_success_no_fallback(self):
        r = self.run_shell('update_indexes() { return 0; }; download_packages() { return 0; }; prepare_downloads')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("APT_MIRROR=https://us.archive.ubuntu.com/ubuntu", r.stdout)
