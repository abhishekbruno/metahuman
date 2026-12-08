"""Self-diagnostic runner for the MetaHuman MCP server installation.

Checks:
  1. Python version (requires 3.12+)
  2. Package imports (all metahuman_mcp modules)
  3. Config load and allowed-root existence
  4. DNA file count in allowed roots
  5. Codex config.toml presence and metahuman-mcp registration
  6. Optional live stdio MCP handshake test (--check-live-stdio)

Exit code 0 = all checks pass. Non-zero = at least one failure.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
from pathlib import Path
import subprocess  # nosec B404
import sys

REQUIRED_PYTHON = (3, 12)
SERVER_KEY = "metahuman-mcp"


def _check(label: str, passed: bool, detail: str = "") -> bool:
    icon = "PASS" if passed else "FAIL"
    suffix = f"  ({detail})" if detail else ""
    print(f"  [{icon}] {label}{suffix}")
    return passed


def _check_python() -> bool:
    ver = sys.version_info
    ok = ver >= REQUIRED_PYTHON
    return _check(
        f"Python >= {REQUIRED_PYTHON[0]}.{REQUIRED_PYTHON[1]}",
        ok,
        f"found {ver.major}.{ver.minor}.{ver.micro}",
    )


def _check_imports() -> bool:
    modules = [
        "metahuman_mcp",
        "metahuman_mcp.config",
        "metahuman_mcp.security",
        "metahuman_mcp.dna_inspector",
        "metahuman_mcp.unreal_bridge",
        "metahuman_mcp.capabilities",
        "metahuman_mcp.tools",
        "metahuman_mcp.server",
    ]
    all_ok = True
    for mod in modules:
        try:
            __import__(mod)
            _check(f"import {mod}", True)
        except ImportError as exc:
            _check(f"import {mod}", False, str(exc))
            all_ok = False
    return all_ok


def _check_config() -> bool:
    try:
        from metahuman_mcp.config import load_config

        config = load_config()
        ok = True
        _check("config loads", True, f"{len(config.allowed_roots)} allowed roots")
        for root in config.allowed_roots:
            exists = root.is_dir()
            _check(f"  root exists: {root}", exists)
            if not exists:
                ok = False
        return ok
    except Exception as exc:
        _check("config loads", False, str(exc))
        return False


def _check_dna_files() -> bool:
    try:
        from metahuman_mcp.config import load_config

        config = load_config()
        total = 0
        for root in config.allowed_roots:
            if not root.is_dir():
                continue
            count = sum(1 for _ in root.rglob("*.dna"))
            total += count
            _check(f"  DNA files in {root.name}", True, f"{count} .dna files found")
        return total > 0
    except Exception as exc:
        _check("DNA file scan", False, str(exc))
        return False


def _check_codex_config() -> bool:
    config_path = Path.home() / ".codex" / "config.toml"
    if not config_path.is_file():
        return _check("~/.codex/config.toml exists", False)
    _check("~/.codex/config.toml exists", True)
    text = config_path.read_text(encoding="utf-8", errors="replace")
    registered = SERVER_KEY in text
    return _check(f"'{SERVER_KEY}' registered in config.toml", registered)


def _live_stdio_test() -> bool:
    """Launch the server as a subprocess and test handshake + tools/list + metahuman_status."""
    print("\n  [Live stdio test]")

    handshake_msgs = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "doctor", "version": "1.0"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "metahuman_status",
                "arguments": {"include_bridge_probe": False},
            },
        },
    ]

    stdin_data = "\n".join(json.dumps(m, separators=(",", ":")) for m in handshake_msgs) + "\n"

    env = os.environ.copy()
    # Ensure the package is importable in the subprocess
    src_dir = str(Path(__file__).parent.parent)
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{src_dir}{os.pathsep}{existing_pp}" if existing_pp else src_dir

    try:
        proc = subprocess.run(  # nosec B603
            [sys.executable, "-m", "metahuman_mcp"],
            input=stdin_data.encode("utf-8"),
            capture_output=True,
            timeout=15,
            env=env,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return _check("live stdio test", False, "subprocess timed out after 15s")
    except OSError as exc:
        return _check("live stdio test", False, f"subprocess launch failed: {exc}")

    stdout = proc.stdout.decode("utf-8", errors="replace")
    stderr = proc.stderr.decode("utf-8", errors="replace")

    if stderr.strip():
        print(f"    stderr: {stderr.strip()[:400]!a}")

    lines = [ln.strip() for ln in stdout.splitlines() if ln.strip()]
    if not lines:
        return _check("live stdio test", False, "no JSON output from server")

    parsed: list[dict] = []
    for ln in lines:
        with contextlib.suppress(json.JSONDecodeError):
            parsed.append(json.loads(ln))

    has_init = any(p.get("id") == 1 and "result" in p for p in parsed)
    has_tools = any(p.get("id") == 2 and "result" in p for p in parsed)
    has_status = any(p.get("id") == 3 and "result" in p for p in parsed)

    _check("initialize response", has_init)
    _check("tools/list response", has_tools)
    if has_tools:
        init_res = next(p for p in parsed if p.get("id") == 2)
        tools = init_res.get("result", {}).get("tools", [])
        tool_names = [t.get("name") for t in tools]
        _check(
            "all 5 tools present",
            set(tool_names)
            >= {
                "metahuman_status",
                "metahuman_detect_capabilities",
                "metahuman_list_assets",
                "metahuman_inspect_dna",
                "metahuman_validate_dna",
            },
            f"found: {tool_names}",
        )
    _check("metahuman_status response", has_status)
    if has_status:
        status_res = next(p for p in parsed if p.get("id") == 3)
        content = status_res.get("result", {}).get("content", [])
        status_text = content[0].get("text", "") if content else ""
        try:
            status_obj = json.loads(status_text)
            _check("status.read_only_enforced", status_obj.get("read_only_enforced") is True)
        except (json.JSONDecodeError, KeyError):
            _check("status JSON parseable", False)

    return has_init and has_tools and has_status


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="metahuman-doctor", description="Diagnose metahuman-mcp installation.")
    p.add_argument("--check-live-stdio", action="store_true", help="Run live stdio MCP handshake test.")
    args = p.parse_args(argv)

    all_ok = True

    print("\n=== MetaHuman MCP Doctor ===\n")

    print("[1] Python version")
    all_ok &= _check_python()

    print("\n[2] Package imports")
    all_ok &= _check_imports()

    print("\n[3] Configuration")
    all_ok &= _check_config()

    print("\n[4] DNA asset discovery")
    _check_dna_files()  # warning only, not failure

    print("\n[5] Codex registration")
    all_ok &= _check_codex_config()

    if args.check_live_stdio:
        print("\n[6] Live stdio MCP test")
        all_ok &= _live_stdio_test()

    print(f"\n=== Result: {'PASS' if all_ok else 'FAIL'} ===\n")
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
