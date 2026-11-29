"""Unit tests for the security module."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from metahuman_mcp.security import (
    SecurityError,
    normalize_allowed_roots,
    sanitize_public_path,
    validate_filesystem_path,
    validate_loopback_url,
    validate_ue_package_path,
)


class TestNormalizeAllowedRoots(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_valid_existing_dir(self):
        roots = normalize_allowed_roots([self.tmp], require_existing=True)
        self.assertEqual(len(roots), 1)
        self.assertIsInstance(roots[0], Path)

    def test_nonexistent_root_raises_when_required(self):
        with self.assertRaises(SecurityError):
            normalize_allowed_roots([r"C:\NoSuchPath_xyz_789"], require_existing=True)

    def test_traversal_in_root_rejected(self):
        with self.assertRaises(SecurityError):
            normalize_allowed_roots([self.tmp + r"\..\.."], require_existing=False)

    def test_unc_path_rejected(self):
        with self.assertRaises(SecurityError):
            normalize_allowed_roots([r"\\server\share"], require_existing=False)

    def test_empty_string_rejected(self):
        with self.assertRaises(SecurityError):
            normalize_allowed_roots([""], require_existing=False)

    def test_control_char_rejected(self):
        with self.assertRaises(SecurityError):
            normalize_allowed_roots(["C:\\path\x00hack"], require_existing=False)


class TestValidateFilesystemPath(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.allowed = [Path(self.tmp)]
        # Create a test .dna file
        self.dna_file = Path(self.tmp) / "test.dna"
        self.dna_file.write_bytes(b"test")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_valid_file_in_root(self):
        result = validate_filesystem_path(
            str(self.dna_file), self.allowed, allowed_extensions=(".dna",), must_exist=True
        )
        self.assertEqual(result.name, "test.dna")

    def test_path_outside_root_rejected(self):
        with self.assertRaises(SecurityError):
            validate_filesystem_path(
                r"C:\Windows\System32\cmd.exe",
                self.allowed,
                must_exist=False,
            )

    def test_traversal_rejected(self):
        with self.assertRaises(SecurityError):
            validate_filesystem_path(
                str(self.dna_file) + r"\..\..\..\Windows",
                self.allowed,
                must_exist=False,
            )

    def test_wrong_extension_rejected(self):
        txt = Path(self.tmp) / "test.txt"
        txt.write_text("x")
        with self.assertRaises(SecurityError):
            validate_filesystem_path(
                str(txt), self.allowed, allowed_extensions=(".dna",), must_exist=True
            )

    def test_missing_file_raises(self):
        with self.assertRaises(FileNotFoundError):
            validate_filesystem_path(
                str(Path(self.tmp) / "missing.dna"),
                self.allowed,
                allowed_extensions=(".dna",),
                must_exist=True,
            )

    def test_unc_path_rejected(self):
        with self.assertRaises(SecurityError):
            validate_filesystem_path(r"\\server\share\file.dna", self.allowed, must_exist=False)

    def test_ads_rejected(self):
        # NTFS Alternate Data Stream colon after drive letter
        with self.assertRaises(SecurityError):
            validate_filesystem_path(
                str(self.dna_file) + ":stream",
                self.allowed,
                must_exist=False,
            )

    def test_null_byte_rejected(self):
        with self.assertRaises(SecurityError):
            validate_filesystem_path(
                str(self.dna_file) + "\x00evil",
                self.allowed,
                must_exist=False,
            )

    def test_allow_dir(self):
        result = validate_filesystem_path(
            self.tmp, self.allowed, must_exist=True, allow_dir=True
        )
        self.assertTrue(result.is_dir())


class TestValidateLoopbackUrl(unittest.TestCase):
    def test_valid_loopback(self):
        url = validate_loopback_url("http://127.0.0.1:8000/mcp")
        self.assertEqual(url, "http://127.0.0.1:8000/mcp")

    def test_localhost(self):
        url = validate_loopback_url("http://localhost:9000/mcp")
        self.assertIn("localhost", url)

    def test_external_host_rejected(self):
        with self.assertRaises(SecurityError):
            validate_loopback_url("http://evil.com/mcp")

    def test_https_rejected(self):
        with self.assertRaises(SecurityError):
            validate_loopback_url("https://127.0.0.1:8000/mcp")

    def test_credentials_rejected(self):
        with self.assertRaises(SecurityError):
            validate_loopback_url("http://user:pass@127.0.0.1/mcp")

    def test_query_string_rejected(self):
        with self.assertRaises(SecurityError):
            validate_loopback_url("http://127.0.0.1:8000/mcp?foo=bar")


class TestValidateUePackagePath(unittest.TestCase):
    def test_valid_path(self):
        p = validate_ue_package_path("/Game/MetaHumans/Ada")
        self.assertEqual(p, "/Game/MetaHumans/Ada")

    def test_traversal_rejected(self):
        with self.assertRaises(SecurityError):
            validate_ue_package_path("/Game/../etc/passwd")

    def test_invalid_scheme_rejected(self):
        with self.assertRaises(SecurityError):
            validate_ue_package_path("file:///etc")


class TestSanitizePublicPath(unittest.TestCase):
    def test_home_prefix_masked(self):
        home = Path.home()
        path = str(home / "some" / "subdir")
        result = sanitize_public_path(path)
        self.assertTrue(result.startswith("%USERPROFILE%"))

    def test_non_home_path_unchanged(self):
        path = r"D:\work\metahuman\data.dna"
        result = sanitize_public_path(path)
        self.assertEqual(result, path)

    def test_empty_string(self):
        self.assertEqual(sanitize_public_path(""), "")


if __name__ == "__main__":
    unittest.main()
