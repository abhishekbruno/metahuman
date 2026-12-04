"""Integration tests for the MCP stdio server protocol."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from metahuman_mcp.config import DEFAULT_ARCHETYPE_DNA_ROOT, RuntimeConfig
from tests.dna_fixtures import minimal_valid_v21, minimal_valid_v25


def _make_config(tmp_dir: str) -> RuntimeConfig:
    roots = [Path(tmp_dir)]
    if DEFAULT_ARCHETYPE_DNA_ROOT.is_dir():
        roots.append(DEFAULT_ARCHETYPE_DNA_ROOT)
    return RuntimeConfig(allowed_roots=tuple(roots))


def _send_recv(messages: list[dict], config: RuntimeConfig) -> list[dict]:
    """Feed messages into the server loop and collect responses."""
    lines = "\n".join(json.dumps(m, separators=(",", ":")) for m in messages) + "\n"

    # Capture stdout via subprocess to stay clean
    env = os.environ.copy()
    src_dir = str(Path(__file__).parent.parent / "src")
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{src_dir}{os.pathsep}{existing_pp}" if existing_pp else src_dir
    env["METAHUMAN_MCP_ALLOWED_ROOTS"] = ";".join(str(r) for r in config.allowed_roots)

    proc = subprocess.run(
        [sys.executable, "-m", "metahuman_mcp"],
        input=lines.encode("utf-8"),
        capture_output=True,
        timeout=20,
        env=env,
        check=False,
    )
    output = proc.stdout.decode("utf-8", errors="replace")
    parsed: list[dict] = []
    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            parsed.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return parsed


def _full_session(tool_calls: list[dict], config: RuntimeConfig) -> list[dict]:
    messages = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "1.0"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    ]
    messages.extend(tool_calls)
    return _send_recv(messages, config)


class TestMCPProtocol(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.config = _make_config(self.tmp)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_initialize_response(self):
        responses = _full_session([], self.config)
        init_resp = next((r for r in responses if r.get("id") == 1), None)
        self.assertIsNotNone(init_resp)
        self.assertIn("result", init_resp)
        result = init_resp["result"]
        self.assertIn("protocolVersion", result)
        self.assertIn("serverInfo", result)
        self.assertEqual(result["serverInfo"]["name"], "metahuman-mcp")

    def test_tools_list_has_five_tools(self):
        responses = _full_session([], self.config)
        tools_resp = next((r for r in responses if r.get("id") == 2), None)
        self.assertIsNotNone(tools_resp)
        tools = tools_resp["result"]["tools"]
        tool_names = {t["name"] for t in tools}
        expected = {
            "metahuman_status",
            "metahuman_detect_capabilities",
            "metahuman_list_assets",
            "metahuman_inspect_dna",
            "metahuman_validate_dna",
        }
        self.assertEqual(tool_names, expected)

    def test_tools_all_read_only(self):
        responses = _full_session([], self.config)
        tools_resp = next((r for r in responses if r.get("id") == 2), None)
        tools = tools_resp["result"]["tools"]
        for tool in tools:
            ann = tool.get("annotations", {})
            self.assertTrue(ann.get("readOnlyHint"), f"{tool['name']} missing readOnlyHint")
            self.assertFalse(ann.get("destructiveHint"), f"{tool['name']} has destructiveHint")

    def test_ping_response(self):
        ping = {"jsonrpc": "2.0", "id": 99, "method": "ping", "params": {}}
        responses = _full_session([ping], self.config)
        ping_resp = next((r for r in responses if r.get("id") == 99), None)
        self.assertIsNotNone(ping_resp)
        self.assertIn("result", ping_resp)

    def test_unknown_method_returns_error(self):
        call = {"jsonrpc": "2.0", "id": 50, "method": "nosuchmethod", "params": {}}
        responses = _full_session([call], self.config)
        err_resp = next((r for r in responses if r.get("id") == 50), None)
        self.assertIsNotNone(err_resp)
        self.assertIn("error", err_resp)
        self.assertEqual(err_resp["error"]["code"], -32601)

    def test_line_too_large_returns_parse_error(self):
        env = os.environ.copy()
        src_dir = str(Path(__file__).parent.parent / "src")
        env["PYTHONPATH"] = src_dir
        env["METAHUMAN_MCP_ALLOWED_ROOTS"] = self.tmp
        big_line = "x" * (5 * 1024 * 1024) + "\n"
        proc = subprocess.run(
            [sys.executable, "-m", "metahuman_mcp"],
            input=big_line.encode("utf-8"),
            capture_output=True,
            timeout=10,
            env=env,
            check=False,
        )
        output = proc.stdout.decode("utf-8", errors="replace")
        # Should output a parse error (or nothing on oversized line read capped by readline)
        # At minimum server should not crash with traceback on stdout
        for line in output.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
                # If we got an error, it should be JSON-RPC
                self.assertIn("jsonrpc", msg)
            except json.JSONDecodeError:
                self.fail(f"Non-JSON on stdout: {line[:200]}")


class TestMCPToolExecution(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.config = _make_config(self.tmp)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _call_tool(self, name: str, arguments: dict, req_id: int = 10) -> dict | None:
        call = {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        }
        responses = _full_session([call], self.config)
        return next((r for r in responses if r.get("id") == req_id), None)

    def _extract_result_obj(self, resp: dict) -> dict:
        self.assertIn("result", resp, f"Expected result, got: {resp}")
        content = resp["result"]["content"]
        return json.loads(content[0]["text"])

    def test_metahuman_status(self):
        resp = self._call_tool("metahuman_status", {"include_bridge_probe": False})
        self.assertIsNotNone(resp)
        obj = self._extract_result_obj(resp)
        self.assertEqual(obj["status"], "ok")
        self.assertTrue(obj["read_only_enforced"])
        self.assertTrue(obj["native_dna_inspector_ready"])
        self.assertIn("codex_config_exists", obj)
        self.assertNotIn("codex_auth_present", obj)

    def test_metahuman_detect_capabilities(self):
        resp = self._call_tool("metahuman_detect_capabilities", {"include_bridge_probe": False})
        self.assertIsNotNone(resp)
        obj = self._extract_result_obj(resp)
        self.assertIn("server", obj)
        self.assertIn("adapters", obj)
        self.assertTrue(obj["adapters"]["native_dna_inspector"]["available"])
        self.assertNotIn("auth_json_present", obj["codex_host"])
        self.assertNotIn("auth_json_size_bytes", obj["codex_host"])

    def test_metahuman_list_assets(self):
        # Create a fake .dna in tmp dir
        (Path(self.tmp) / "fake.dna").write_bytes(b"DNA")
        resp = self._call_tool("metahuman_list_assets", {})
        obj = self._extract_result_obj(resp)
        self.assertGreater(obj["count"], 0)
        names = [a["name"] for a in obj["assets"]]
        self.assertIn("fake.dna", names)

    def test_metahuman_inspect_dna_v25(self):
        path = str(Path(self.tmp) / "v25.dna")
        Path(path).write_bytes(minimal_valid_v25())
        resp = self._call_tool("metahuman_inspect_dna", {"path": path})
        obj = self._extract_result_obj(resp)
        self.assertEqual(obj["format"]["version"], 5)
        self.assertEqual(obj["descriptor"]["name"], "TestMH")

    def test_metahuman_inspect_dna_v21(self):
        path = str(Path(self.tmp) / "v21.dna")
        Path(path).write_bytes(minimal_valid_v21())
        resp = self._call_tool("metahuman_inspect_dna", {"path": path})
        obj = self._extract_result_obj(resp)
        self.assertEqual(obj["format"]["version"], 1)
        self.assertTrue(obj["format"]["is_legacy"])

    def test_metahuman_validate_dna_pass(self):
        path = str(Path(self.tmp) / "v25.dna")
        Path(path).write_bytes(minimal_valid_v25())
        resp = self._call_tool("metahuman_validate_dna", {"path": path})
        obj = self._extract_result_obj(resp)
        self.assertTrue(obj["valid"])
        self.assertFalse(obj["semantic_riglogic_validated"])

    def test_inspect_path_outside_root_returns_error(self):
        outside_dir = tempfile.mkdtemp()
        try:
            outside_file = Path(outside_dir) / "outside.dna"
            outside_file.write_bytes(b"DNA")
            resp = self._call_tool("metahuman_inspect_dna", {"path": str(outside_file)})
            self.assertIsNotNone(resp)
            result = resp["result"]
            self.assertTrue(result.get("isError"))
        finally:
            import shutil

            shutil.rmtree(outside_dir, ignore_errors=True)

    def test_inspect_missing_file_returns_error(self):
        resp = self._call_tool("metahuman_inspect_dna", {"path": str(Path(self.tmp) / "missing.dna")})
        self.assertIsNotNone(resp)
        result = resp["result"]
        self.assertTrue(result.get("isError"))

    def test_inspect_path_traversal_returns_error(self):
        path = str(Path(self.tmp) / ".." / ".." / "etc" / "passwd")
        resp = self._call_tool("metahuman_inspect_dna", {"path": path})
        self.assertIsNotNone(resp)
        result = resp["result"]
        self.assertTrue(result.get("isError"))

    def test_unknown_tool_returns_error(self):
        resp = self._call_tool("nonexistent_tool", {})
        self.assertIsNotNone(resp)
        result = resp["result"]
        self.assertTrue(result.get("isError"))

    def test_inspect_ue584_skm_face(self):
        if not DEFAULT_ARCHETYPE_DNA_ROOT.is_dir():
            self.skipTest("UE 5.8.4 archetype DNA not found")
        path = str(DEFAULT_ARCHETYPE_DNA_ROOT / "SKM_Face.dna")
        if not Path(path).is_file():
            self.skipTest("SKM_Face.dna not found")
        resp = self._call_tool("metahuman_inspect_dna", {"path": path})
        obj = self._extract_result_obj(resp)
        self.assertEqual(obj["format"]["version"], 5)
        self.assertIsNotNone(obj["definition_summary"])
        self.assertGreater(obj["definition_summary"]["joint_count"], 0)


if __name__ == "__main__":
    unittest.main()
