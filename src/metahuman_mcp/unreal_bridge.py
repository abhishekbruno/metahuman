"""Read-only loopback HTTP/SSE client for probing the existing Unreal-Codex MCP bridge.

Never contacts non-loopback hosts, never follows HTTP redirects, and never calls
asset mutation tools. Used strictly for capability and status detection (and
optional read-only asset listing when a live bridge exposes safe discovery tools).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
import socket
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
import urllib.request

from . import SERVER_NAME, __version__
from .security import SecurityError, validate_loopback_url


class UnrealBridgeError(RuntimeError):
    """Raised when communication with the Unreal MCP bridge fails."""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Block HTTP redirects so requests stay pinned to validated loopback hosts."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        raise UnrealBridgeError(f"Blocked unexpected HTTP {code} redirect to {newurl}")


@dataclass(frozen=True)
class BridgeProbeResult:
    endpoint: str
    reachable: bool
    mcp_initialized: bool
    protocol_version: str | None = None
    server_info: dict[str, Any] | None = None
    tool_names: list[str] = field(default_factory=list)
    toolsets: list[str] = field(default_factory=list)
    metahuman_toolset_present: bool = False
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "endpoint": self.endpoint,
            "reachable": self.reachable,
            "mcp_initialized": self.mcp_initialized,
            "protocol_version": self.protocol_version,
            "server_info": self.server_info,
            "tool_names": self.tool_names,
            "toolsets": self.toolsets,
            "metahuman_toolset_present": self.metahuman_toolset_present,
            "error": self.error,
        }


def _parse_mcp_http_payload(raw_bytes: bytes, content_type: str) -> list[dict[str, Any]]:
    """Decode an MCP JSON or SSE (`text/event-stream`) HTTP response body."""
    text = raw_bytes.decode("utf-8", errors="replace").strip()
    if not text:
        return []
    ctype = content_type.lower()
    if "text/event-stream" in ctype or text.startswith(("event:", "data:")):
        messages: list[dict[str, Any]] = []
        data_lines: list[str] = []
        for raw_line in text.splitlines():
            line = raw_line.rstrip("\r")
            if not line:
                if data_lines:
                    joined = "\n".join(data_lines)
                    data_lines.clear()
                    try:
                        parsed = json.loads(joined)
                        if isinstance(parsed, dict):
                            messages.append(parsed)
                    except json.JSONDecodeError:
                        pass
                continue
            if line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
        if data_lines:
            joined = "\n".join(data_lines)
            try:
                parsed = json.loads(joined)
                if isinstance(parsed, dict):
                    messages.append(parsed)
            except json.JSONDecodeError:
                pass
        return messages

    parsed = json.loads(text)
    if isinstance(parsed, dict):
        return [parsed]
    if isinstance(parsed, list):
        return [item for item in parsed if isinstance(item, dict)]
    return []


class UnrealBridgeClient:
    """Minimal dependency-free read-only Streamable HTTP MCP client for loopback Unreal."""

    def __init__(self, endpoint: str, *, timeout_sec: float = 2.0) -> None:
        self.endpoint = validate_loopback_url(endpoint)
        self.timeout_sec = max(0.2, min(float(timeout_sec), 30.0))
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirectHandler())
        self._session_id: str | None = None
        self._protocol_version: str = "2025-03-26"
        self._req_id = 0

    def _tcp_check(self) -> tuple[bool, str | None]:
        parsed = urlparse(self.endpoint)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        try:
            with socket.create_connection((host, port), timeout=min(self.timeout_sec, 1.0)):
                return True, None
        except OSError as exc:
            return False, str(exc)

    def _post(self, payload: dict[str, Any], *, expect_response: bool = True) -> dict[str, Any] | None:
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        if self._protocol_version and payload.get("method") != "initialize":
            headers["MCP-Protocol-Version"] = self._protocol_version

        req = urllib.request.Request(self.endpoint, data=body, headers=headers, method="POST")
        try:
            with self._opener.open(req, timeout=self.timeout_sec) as resp:
                session_hdr = resp.headers.get("Mcp-Session-Id") or resp.headers.get("mcp-session-id")
                if session_hdr:
                    self._session_id = session_hdr
                if not expect_response or resp.status == 202:
                    return None
                raw = resp.read(2 * 1024 * 1024)
                ctype = resp.headers.get("Content-Type", "")
                messages = _parse_mcp_http_payload(raw, ctype)
                target_id = payload.get("id")
                for msg in messages:
                    if target_id is None or msg.get("id") == target_id:
                        return msg
                return None
        except HTTPError as exc:
            raise UnrealBridgeError(f"HTTP {exc.code} from {self.endpoint}: {exc.reason}") from exc
        except URLError as exc:
            raise UnrealBridgeError(f"Connection error to {self.endpoint}: {exc.reason}") from exc
        except (OSError, TimeoutError, json.JSONDecodeError) as exc:
            raise UnrealBridgeError(f"Bridge RPC failure: {exc}") from exc

    def _call_rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._req_id += 1
        req_id = self._req_id
        payload: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": method,
            "params": params or {},
        }
        resp = self._post(payload, expect_response=True)
        if resp is None:
            raise UnrealBridgeError(f"Empty response for JSON-RPC method '{method}'")
        if "error" in resp:
            err = resp["error"]
            raise UnrealBridgeError(f"RPC error on '{method}': {err}")
        result = resp.get("result")
        if not isinstance(result, dict):
            raise UnrealBridgeError(f"Invalid response for JSON-RPC method '{method}'")
        return result

    def probe(self) -> BridgeProbeResult:
        """Probe loopback Unreal MCP bridge availability cleanly and read-only."""
        tcp_ok, tcp_err = self._tcp_check()
        if not tcp_ok:
            return BridgeProbeResult(
                endpoint=self.endpoint,
                reachable=False,
                mcp_initialized=False,
                error=f"Loopback endpoint offline ({tcp_err})",
            )

        try:
            init_res = self._call_rpc(
                "initialize",
                {
                    "protocolVersion": self._protocol_version,
                    "capabilities": {},
                    "clientInfo": {"name": SERVER_NAME, "version": __version__},
                },
            )
            negotiated = str(init_res.get("protocolVersion") or self._protocol_version)
            self._protocol_version = negotiated
            server_info = init_res.get("serverInfo")

            self._post({"jsonrpc": "2.0", "method": "notifications/initialized"}, expect_response=False)

            tools_res = self._call_rpc("tools/list", {})
            tools_list = tools_res.get("tools", []) if isinstance(tools_res, dict) else []
            tool_names = [
                str(t.get("name"))
                for t in tools_list
                if isinstance(t, dict) and t.get("name")
            ]

            toolsets: list[str] = []
            if "list_toolsets" in tool_names:
                try:
                    ts_res = self._call_rpc(
                        "tools/call",
                        {"name": "list_toolsets", "arguments": {}},
                    )
                    toolsets = _extract_toolset_names(ts_res)
                except UnrealBridgeError:
                    toolsets = []

            mh_present = any("metahuman" in ts.lower() for ts in toolsets)
            return BridgeProbeResult(
                endpoint=self.endpoint,
                reachable=True,
                mcp_initialized=True,
                protocol_version=negotiated,
                server_info=server_info if isinstance(server_info, dict) else None,
                tool_names=tool_names,
                toolsets=toolsets,
                metahuman_toolset_present=mh_present,
                error=None,
            )
        except (UnrealBridgeError, SecurityError) as exc:
            return BridgeProbeResult(
                endpoint=self.endpoint,
                reachable=True,
                mcp_initialized=False,
                error=str(exc),
            )


def _extract_toolset_names(call_result: Any) -> list[str]:
    """Best-effort extraction of toolset names from `tools/call` output."""
    if not isinstance(call_result, dict) or call_result.get("isError"):
        return []
    structured = call_result.get("structuredContent")
    if isinstance(structured, dict):
        items = structured.get("toolsets") or structured.get("result") or []
        if isinstance(items, list):
            return [str(x.get("name") if isinstance(x, dict) else x) for x in items]
    content = call_result.get("content")
    if isinstance(content, list):
        names: list[str] = []
        for item in content:
            if not isinstance(item, dict):
                continue
            txt = item.get("text")
            if not isinstance(txt, str):
                continue
            try:
                parsed = json.loads(txt)
                if isinstance(parsed, list):
                    names.extend(str(x.get("name") if isinstance(x, dict) else x) for x in parsed)
                elif isinstance(parsed, dict) and isinstance(parsed.get("toolsets"), list):
                    names.extend(
                        str(x.get("name") if isinstance(x, dict) else x)
                        for x in parsed["toolsets"]
                    )
            except json.JSONDecodeError:
                # Native UE 5.8 sends a markdown list with multiline descriptions.
                names.extend(re.findall(r"^- ([\w.]+):", txt, re.MULTILINE | re.ASCII))
        return names
    return []


def safe_probe_unreal_bridge(endpoint: str, *, timeout_sec: float = 1.5) -> BridgeProbeResult:
    """Safely probe an Unreal MCP endpoint without throwing on offline/invalid loopback URLs."""
    try:
        client = UnrealBridgeClient(endpoint, timeout_sec=timeout_sec)
        return client.probe()
    except SecurityError as exc:
        return BridgeProbeResult(
            endpoint=endpoint,
            reachable=False,
            mcp_initialized=False,
            error=f"Security rejection: {exc}",
        )
