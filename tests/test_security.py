"""Unit and regression tests for path, URL, redirect, junction, and privacy security."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from metahuman_mcp.security import (
    SecurityError,
    normalize_allowed_roots,
    sanitize_public_path,
    validate_filesystem_path,
    validate_loopback_url,
    validate_ue_package_path,
)
from metahuman_mcp.unreal_bridge import UnrealBridgeClient, safe_probe_unreal_bridge


class TestNormalizeAllowedRoots(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_valid_existing_dir(self):
        roots = normalize_allowed_roots([self.tmp], require_existing=True)
        self.assertEqual(len(roots), 1)
        self.assertIsInstance(roots[0], Path)

    def test_nonexistent_root_raises_when_required(self):
        missing = os.path.join(self.tmp, "nonexistent_subdir_789")
        with self.assertRaises(SecurityError):
            normalize_allowed_roots([missing], require_existing=True)

    def test_traversal_in_root_rejected(self):
        with self.assertRaises(SecurityError):
            normalize_allowed_roots([os.path.join(self.tmp, "..", "..")], require_existing=False)

    def test_unc_path_rejected(self):
        with self.assertRaises(SecurityError):
            normalize_allowed_roots([r"\\server\share"], require_existing=False)

    def test_empty_string_rejected(self):
        with self.assertRaises(SecurityError):
            normalize_allowed_roots([""], require_existing=False)

    def test_control_char_rejected(self):
        bad = os.path.join(self.tmp, "path\x00hack")
        with self.assertRaises(SecurityError):
            normalize_allowed_roots([bad], require_existing=False)


class TestValidateFilesystemPath(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.outside_tmp = tempfile.mkdtemp()
        self.allowed = [Path(self.tmp)]
        self.dna_file = Path(self.tmp) / "test.dna"
        self.dna_file.write_bytes(b"test")
        self.outside_dna = Path(self.outside_tmp) / "outside.dna"
        self.outside_dna.write_bytes(b"outside")
        self._junction_paths: list[Path] = []

    def tearDown(self):
        for jp in self._junction_paths:
            if os.path.exists(jp):
                try:
                    os.rmdir(jp)
                except OSError:
                    pass
        shutil.rmtree(self.tmp, ignore_errors=True)
        shutil.rmtree(self.outside_tmp, ignore_errors=True)

    def test_valid_file_in_root(self):
        result = validate_filesystem_path(
            str(self.dna_file), self.allowed, allowed_extensions=(".dna",), must_exist=True
        )
        self.assertEqual(result.name, "test.dna")

    def test_path_outside_root_rejected(self):
        with self.assertRaises(SecurityError):
            validate_filesystem_path(
                str(self.outside_dna),
                self.allowed,
                allowed_extensions=(".dna",),
                must_exist=True,
            )

    def test_traversal_rejected(self):
        with self.assertRaises(SecurityError):
            validate_filesystem_path(
                os.path.join(str(self.dna_file), "..", "..", "outside.dna"),
                self.allowed,
                must_exist=False,
            )

    def test_wrong_extension_rejected(self):
        txt = Path(self.tmp) / "test.txt"
        txt.write_text("x", encoding="utf-8")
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

    @unittest.skipUnless(os.name == "nt", "Windows NTFS junction escape check")
    def test_windows_junction_escape_rejected(self):
        junction = Path(self.tmp) / "escape_junction"
        proc = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(junction), self.outside_tmp],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            self.skipTest(f"mklink /J unavailable: {proc.stderr or proc.stdout}")
        self._junction_paths.append(junction)
        with self.assertRaises(SecurityError):
            validate_filesystem_path(
                str(junction / "outside.dna"),
                self.allowed,
                allowed_extensions=(".dna",),
                must_exist=True,
            )

    @unittest.skipIf(os.name == "nt", "POSIX symlink escape check")
    def test_posix_symlink_escape_rejected(self):
        link_path = Path(self.tmp) / "escape_link.dna"
        os.symlink(self.outside_dna, link_path)
        with self.assertRaises(SecurityError):
            validate_filesystem_path(
                str(link_path),
                self.allowed,
                allowed_extensions=(".dna",),
                must_exist=True,
            )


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

    def test_non_loopback_ipv4_rejected(self):
        with self.assertRaises(SecurityError):
            validate_loopback_url("http://192.168.1.50:8000/mcp")

    def test_https_rejected(self):
        with self.assertRaises(SecurityError):
            validate_loopback_url("https://127.0.0.1:8000/mcp")

    def test_credentials_rejected(self):
        with self.assertRaises(SecurityError):
            # Intentional synthetic Basic Auth negative-test fixture (not a real credential)
            validate_loopback_url("http://user:pass@127.0.0.1/mcp")  # pragma: allowlist secret

    def test_query_string_rejected(self):
        with self.assertRaises(SecurityError):
            validate_loopback_url("http://127.0.0.1:8000/mcp?foo=bar")


class TestUnrealBridgeNetworkHardening(unittest.TestCase):
    def test_http_redirect_blocked(self):
        class _RedirectHandler(BaseHTTPRequestHandler):
            def do_POST(self):
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1:1/redirected")
                self.end_headers()

            def log_message(self, format, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), _RedirectHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            res = safe_probe_unreal_bridge(f"http://127.0.0.1:{port}/mcp", timeout_sec=2.0)
            self.assertTrue(res.reachable)
            self.assertFalse(res.mcp_initialized)
            self.assertIsNotNone(res.error)
            self.assertIn("redirect", res.error.lower())
        finally:
            server.shutdown()
            thread.join(timeout=2.0)
            server.server_close()

    def test_non_loopback_client_rejected_before_network(self):
        with self.assertRaises(SecurityError):
            UnrealBridgeClient("http://example.com/mcp")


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
        expected_prefix = "%USERPROFILE%" if os.name == "nt" else "$HOME"
        self.assertTrue(result.startswith(expected_prefix))

    def test_non_home_path_unchanged(self):
        path = r"D:\work\metahuman\data.dna" if os.name == "nt" else "/opt/metahuman/data.dna"
        result = sanitize_public_path(path)
        self.assertEqual(result, path)

    def test_empty_string(self):
        self.assertEqual(sanitize_public_path(""), "")


if __name__ == "__main__":
    unittest.main()
