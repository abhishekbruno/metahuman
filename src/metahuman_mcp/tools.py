"""MCP tool definitions and dispatch for the MetaHuman read-only inspection server.

All tools carry ``readOnlyHint: true`` and ``destructiveHint: false``.
stdout is used exclusively for JSON-RPC; all diagnostics go to stderr.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .capabilities import detect_capabilities, get_status
from .config import MAX_LIST_ASSETS, RuntimeConfig
from .dna_inspector import DnaParseError, inspect_dna, validate_dna
from .security import SecurityError, sanitize_public_path, validate_filesystem_path

# ---------------------------------------------------------------------------
# Tool schema registry
# ---------------------------------------------------------------------------

TOOLS: list[dict[str, Any]] = [
    {
        "name": "metahuman_status",
        "description": (
            "Return the operational status of the MetaHuman MCP server: "
            "Python version, Unreal installations, bridge reachability, "
            "allowed roots, and read-only enforcement."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "include_bridge_probe": {
                    "type": "boolean",
                    "description": "Whether to probe the loopback Unreal MCP bridge (default true).",
                    "default": True,
                }
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
    },
    {
        "name": "metahuman_detect_capabilities",
        "description": (
            "Detect all MetaHuman-related capabilities on this workstation: "
            "UE installations, MetaHuman plugins, optional content markers, "
            "archetype DNA files, Maya presence, Codex CLI, and bridge state."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "include_bridge_probe": {
                    "type": "boolean",
                    "description": "Whether to probe the loopback Unreal MCP bridge (default true).",
                    "default": True,
                }
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
    },
    {
        "name": "metahuman_list_assets",
        "description": (
            "List MetaHuman DNA asset files found within the configured read-only roots. "
            "Returns paths sanitized of personal directory prefixes."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {
                    "type": "string",
                    "description": (
                        "Optional sub-directory within an allowed root to restrict listing. "
                        "Must be inside a configured allowed root."
                    ),
                }
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
    },
    {
        "name": "metahuman_inspect_dna",
        "description": (
            "Perform bounded, read-only binary inspection of a MetaHuman DNA file. "
            "Returns format version, layer table, descriptor metadata, and definition summary. "
            "Never dumps complete geometry. File must be within a configured allowed root."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Absolute path to the .dna file to inspect.",
                },
                "include_definition": {
                    "type": "boolean",
                    "description": "Include definition table summary (joint/mesh counts, LOD mappings). Default true.",
                    "default": True,
                },
                "compute_sha256": {
                    "type": "boolean",
                    "description": "Include SHA-256 digest of the file. Default true.",
                    "default": True,
                },
            },
            "required": ["path"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
    },
    {
        "name": "metahuman_validate_dna",
        "description": (
            "Perform bounded structural validation of a MetaHuman DNA file. "
            "Checks binary framing, IndexTable/SectionLookupTable bounds, descriptor metadata, "
            "LOD mappings, mesh-blendshape mapping, and joint hierarchy acyclicity. "
            "Explicitly notes which checks require RigLogic runtime semantic validation."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Absolute path to the .dna file to validate.",
                },
                "strict": {
                    "type": "boolean",
                    "description": "Treat warnings as failures. Default false.",
                    "default": False,
                },
            },
            "required": ["path"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
    },
]


# ---------------------------------------------------------------------------
# Tool execution
# ---------------------------------------------------------------------------

def _result_content(data: Any) -> list[dict[str, Any]]:
    """Wrap a serialisable object as an MCP content array."""
    return [{"type": "text", "text": json.dumps(data, indent=2, default=str)}]


def _error_result(code: str, message: str, data: Any = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"error": {"code": code, "message": message}}
    if data is not None:
        payload["error"]["data"] = data
    return {
        "isError": True,
        "content": [{"type": "text", "text": json.dumps(payload, indent=2)}],
    }


def execute_tool(
    name: str,
    arguments: dict[str, Any],
    config: RuntimeConfig,
) -> dict[str, Any]:
    """Dispatch a tool call and return an MCP ``tools/call`` result object."""
    try:
        if name == "metahuman_status":
            probe = bool(arguments.get("include_bridge_probe", True))
            result = get_status(config, include_bridge_probe=probe)
            return {"content": _result_content(result)}

        elif name == "metahuman_detect_capabilities":
            probe = bool(arguments.get("include_bridge_probe", True))
            result = detect_capabilities(config, include_bridge_probe=probe)
            return {"content": _result_content(result)}

        elif name == "metahuman_list_assets":
            return _list_assets(arguments, config)

        elif name == "metahuman_inspect_dna":
            return _inspect_dna(arguments, config)

        elif name == "metahuman_validate_dna":
            return _validate_dna(arguments, config)

        else:
            return _error_result("unknown_tool", f"Unknown tool: {name!r}")

    except SecurityError as exc:
        return _error_result("security_violation", str(exc))
    except (OSError, PermissionError) as exc:
        return _error_result("io_error", str(exc))
    except Exception as exc:
        return _error_result("internal_error", f"Unexpected error: {type(exc).__name__}: {exc}")


def _list_assets(arguments: dict[str, Any], config: RuntimeConfig) -> dict[str, Any]:
    raw_root = arguments.get("root")
    search_roots: list[Path] = []

    if raw_root is not None:
        try:
            validated = validate_filesystem_path(
                raw_root,
                config.allowed_roots,
                allowed_extensions=None,
                must_exist=True,
                allow_dir=True,
            )
            search_roots = [validated]
        except SecurityError as exc:
            return _error_result("security_violation", str(exc))
    else:
        search_roots = [r for r in config.allowed_roots if r.is_dir()]

    assets: list[dict[str, Any]] = []
    cap = MAX_LIST_ASSETS
    truncated = False
    for root in search_roots:
        for dna_path in sorted(root.rglob("*.dna")):
            try:
                canonical = validate_filesystem_path(
                    dna_path,
                    [root],
                    allowed_extensions=(".dna",),
                    must_exist=True,
                )
            except (SecurityError, OSError):
                continue
            if len(assets) >= cap:
                truncated = True
                break
            try:
                st = canonical.stat()
                size = st.st_size
            except OSError:
                size = -1
            assets.append(
                {
                    "path": sanitize_public_path(str(canonical)),
                    "name": canonical.name,
                    "size_bytes": size,
                    "root": sanitize_public_path(str(root)),
                }
            )
        if truncated:
            break

    return {
        "content": _result_content(
            {
                "count": len(assets),
                "truncated": truncated,
                "cap": cap,
                "assets": assets,
            }
        )
    }


def _inspect_dna(arguments: dict[str, Any], config: RuntimeConfig) -> dict[str, Any]:
    raw_path = arguments.get("path")
    if not raw_path or not isinstance(raw_path, str):
        return _error_result("invalid_argument", "'path' argument is required and must be a string")

    include_definition = bool(arguments.get("include_definition", True))
    compute_sha256 = bool(arguments.get("compute_sha256", True))

    try:
        result = inspect_dna(
            raw_path,
            config=config,
            include_definition=include_definition,
            compute_sha256=compute_sha256,
        )
    except SecurityError as exc:
        return _error_result("security_violation", str(exc))
    except DnaParseError as exc:
        return _error_result(exc.code, exc.message)
    except FileNotFoundError as exc:
        return _error_result("file_not_found", str(exc))
    except (OSError, PermissionError) as exc:
        return _error_result("io_error", str(exc))

    # Sanitize path in result
    result["file_path"] = sanitize_public_path(result.get("file_path", raw_path))
    return {"content": _result_content(result)}


def _validate_dna(arguments: dict[str, Any], config: RuntimeConfig) -> dict[str, Any]:
    raw_path = arguments.get("path")
    if not raw_path or not isinstance(raw_path, str):
        return _error_result("invalid_argument", "'path' argument is required and must be a string")

    strict = bool(arguments.get("strict", False))

    result = validate_dna(raw_path, config=config, strict=strict)
    result["file_path"] = sanitize_public_path(result.get("file_path", raw_path))
    return {"content": _result_content(result)}
