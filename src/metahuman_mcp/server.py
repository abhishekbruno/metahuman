"""stdio MCP server main loop for the MetaHuman read-only inspection server.

Protocol: JSON-RPC 2.0, newline-delimited UTF-8 on stdin/stdout.
stdout carries ONLY MCP messages.  All diagnostics go to stderr.
"""

from __future__ import annotations

import io
import json
import sys
from typing import Any

from . import SERVER_NAME, SUPPORTED_PROTOCOL_VERSIONS, __version__
from .config import MCP_MAX_LINE_BYTES, RuntimeConfig
from .tools import TOOLS, execute_tool


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _log(msg: str) -> None:
    """Write a diagnostic message strictly to stderr."""
    print(f"[metahuman-mcp] {msg}", file=sys.stderr, flush=True)


def _send(obj: Any) -> None:
    """Serialise *obj* as a single compact UTF-8 JSON line on stdout."""
    line = json.dumps(obj, separators=(",", ":"), default=str)
    sys.stdout.buffer.write(line.encode("utf-8"))
    sys.stdout.buffer.write(b"\n")
    sys.stdout.buffer.flush()


def _rpc_response(req_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _rpc_error(req_id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


# JSON-RPC error codes
_ERR_PARSE = -32700
_ERR_INVALID_REQUEST = -32600
_ERR_METHOD_NOT_FOUND = -32601
_ERR_INVALID_PARAMS = -32602
_ERR_INTERNAL = -32603


# ---------------------------------------------------------------------------
# MCP method handlers
# ---------------------------------------------------------------------------

def _handle_initialize(params: dict[str, Any], config: RuntimeConfig) -> dict[str, Any]:
    client_proto = params.get("protocolVersion", "")
    negotiated = (
        client_proto if client_proto in SUPPORTED_PROTOCOL_VERSIONS
        else SUPPORTED_PROTOCOL_VERSIONS[0]
    )
    _log(f"initialize: client proto={client_proto!r}  negotiated={negotiated!r}")
    return {
        "protocolVersion": negotiated,
        "serverInfo": {"name": SERVER_NAME, "version": __version__},
        "capabilities": {
            "tools": {"listChanged": False},
        },
    }


def _handle_tools_list() -> dict[str, Any]:
    return {"tools": TOOLS}


def _handle_tools_call(params: dict[str, Any], config: RuntimeConfig) -> dict[str, Any]:
    name = params.get("name")
    if not name or not isinstance(name, str):
        raise ValueError("'name' field is required in tools/call params")
    arguments = params.get("arguments") or {}
    if not isinstance(arguments, dict):
        raise ValueError("'arguments' must be an object in tools/call params")
    return execute_tool(name, arguments, config)


# ---------------------------------------------------------------------------
# Main server loop
# ---------------------------------------------------------------------------

def run(config: RuntimeConfig, *, _stdin: io.RawIOBase | None = None, _stdout: io.RawIOBase | None = None) -> None:
    """Block and serve MCP requests over stdio until stdin closes."""
    _log(f"server starting — {SERVER_NAME} v{__version__}")
    _log(f"allowed roots: {[str(r) for r in config.allowed_roots]}")

    initialized = False
    raw_in = _stdin or sys.stdin.buffer

    while True:
        try:
            line_bytes = raw_in.readline(MCP_MAX_LINE_BYTES + 1)
        except KeyboardInterrupt:
            _log("interrupted by KeyboardInterrupt — shutting down")
            break
        except OSError as exc:
            _log(f"stdin read error: {exc} — shutting down")
            break

        if not line_bytes:
            _log("stdin EOF — shutting down")
            break

        line_bytes = line_bytes.rstrip(b"\r\n")
        if not line_bytes:
            continue

        if len(line_bytes) > MCP_MAX_LINE_BYTES:
            _send(_rpc_error(None, _ERR_PARSE, "Request line exceeds maximum byte limit"))
            continue

        # Parse JSON
        try:
            request = json.loads(line_bytes.decode("utf-8", errors="replace"))
        except json.JSONDecodeError as exc:
            _send(_rpc_error(None, _ERR_PARSE, f"JSON parse error: {exc}"))
            continue

        if not isinstance(request, dict):
            _send(_rpc_error(None, _ERR_INVALID_REQUEST, "Request must be a JSON object"))
            continue

        req_id = request.get("id")  # None for notifications
        method = request.get("method", "")
        params = request.get("params") or {}
        if not isinstance(params, dict):
            params = {}

        is_notification = req_id is None

        # Route
        try:
            if method == "initialize":
                result = _handle_initialize(params, config)
                initialized = True
                _send(_rpc_response(req_id, result))

            elif method == "notifications/initialized":
                _log("client acknowledged initialization")
                # notification — no response

            elif method == "ping":
                if not is_notification:
                    _send(_rpc_response(req_id, {}))

            elif not initialized and method != "initialize":
                if not is_notification:
                    _send(_rpc_error(req_id, _ERR_INVALID_REQUEST, "Server not yet initialized"))

            elif method == "tools/list":
                _send(_rpc_response(req_id, _handle_tools_list()))

            elif method == "tools/call":
                result = _handle_tools_call(params, config)
                if not is_notification:
                    _send(_rpc_response(req_id, result))

            elif method.startswith("notifications/"):
                _log(f"received notification: {method!r}")
                # notifications never send a response

            else:
                if not is_notification:
                    _send(_rpc_error(req_id, _ERR_METHOD_NOT_FOUND, f"Method not found: {method!r}"))

        except ValueError as exc:
            if not is_notification:
                _send(_rpc_error(req_id, _ERR_INVALID_PARAMS, str(exc)))
        except Exception as exc:  # noqa: BLE001
            _log(f"unhandled error handling method={method!r}: {type(exc).__name__}: {exc}")
            if not is_notification:
                _send(_rpc_error(req_id, _ERR_INTERNAL, f"Internal server error: {exc}"))

    _log("server stopped")
