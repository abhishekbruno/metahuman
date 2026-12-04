"""Configuration and resource bounds for metahuman-mcp."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
import json
import os
from pathlib import Path

from .security import SecurityError, normalize_allowed_roots, validate_loopback_url

DEFAULT_WORKSPACE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ARCHETYPE_DNA_ROOT = Path(
    r"D:\UE_5.8\Engine\Plugins\MetaHuman\MetaHumanCoreTechLib\Content\ArchetypeDNA"
)
DEFAULT_UNREAL_MCP_ENDPOINT = "http://127.0.0.1:8000/mcp"

# Hard resource caps for bounded parsing and compact MCP responses.
MAX_DNA_FILE_BYTES = 256 * 1024 * 1024
MAX_SECTION_PARSE_BYTES = 8 * 1024 * 1024
MAX_INDEX_ENTRIES = 128
MAX_METADATA_ENTRIES = 1024
MAX_VECTOR_ELEMENTS = 250_000
MAX_STRING_BYTES = 65_536
MAX_LIST_ASSETS = 500
MAX_MESH_NAMES_RETURNED = 64
MAX_ANCHOR_ERRORS_RETURNED = 32
MCP_MAX_LINE_BYTES = 4 * 1024 * 1024


@dataclass(frozen=True)
class RuntimeConfig:
    """Immutable validated configuration for the read-only MetaHuman MCP server."""

    allowed_roots: tuple[Path, ...]
    unreal_mcp_endpoint: str = DEFAULT_UNREAL_MCP_ENDPOINT
    legacy_calib_dir: Path | None = None
    max_dna_file_bytes: int = MAX_DNA_FILE_BYTES
    max_section_parse_bytes: int = MAX_SECTION_PARSE_BYTES
    unreal_timeout_sec: float = 5.0
    extra_roots_configured: tuple[Path, ...] = field(default_factory=tuple)


def _split_env_paths(raw: str) -> list[str]:
    if not raw:
        return []
    return [part.strip() for part in raw.split(";") if part.strip()]


def load_config(
    config_file: Path | None = None,
    extra_roots: Iterable[str | Path] = (),
    unreal_endpoint: str | None = None,
    legacy_calib_dir: str | Path | None = None,
) -> RuntimeConfig:
    """Load and validate server configuration without inspecting credential secrets."""
    file_data: dict = {}
    if config_file is not None:
        cfg_path = Path(config_file)
        if not cfg_path.is_file():
            raise ValueError(f"Configuration file not found: {cfg_path}")
        raw_text = cfg_path.read_text(encoding="utf-8-sig")
        loaded = json.loads(raw_text)
        if not isinstance(loaded, dict):
            raise ValueError("Configuration JSON root must be an object")
        file_data = loaded

    base_roots: list[Path] = [DEFAULT_WORKSPACE_ROOT]
    if DEFAULT_ARCHETYPE_DNA_ROOT.is_dir():
        base_roots.append(DEFAULT_ARCHETYPE_DNA_ROOT)

    raw_extras: list[str | Path] = []
    raw_extras.extend(file_data.get("allowed_roots", []))
    raw_extras.extend(_split_env_paths(os.environ.get("METAHUMAN_MCP_ALLOWED_ROOTS", "")))
    raw_extras.extend(extra_roots)

    validated_base = normalize_allowed_roots(base_roots, require_existing=True)
    validated_extras = normalize_allowed_roots(raw_extras, require_existing=True)

    # Deduplicate preserving order.
    combined: list[Path] = []
    seen: set[str] = set()
    for root in (*validated_base, *validated_extras):
        key = os.path.normcase(str(root))
        if key not in seen:
            seen.add(key)
            combined.append(root)

    endpoint_raw = (
        unreal_endpoint
        or file_data.get("unreal_mcp_endpoint")
        or os.environ.get("METAHUMAN_MCP_UNREAL_ENDPOINT")
        or DEFAULT_UNREAL_MCP_ENDPOINT
    )
    endpoint = validate_loopback_url(str(endpoint_raw))

    calib_raw = (
        legacy_calib_dir
        or file_data.get("legacy_calib_dir")
        or os.environ.get("METAHUMAN_DNA_CALIB_DIR")
    )
    calib_path: Path | None = None
    if calib_raw:
        # Must be a clean local directory path if explicitly configured.
        calib_roots = normalize_allowed_roots([calib_raw], require_existing=False)
        if calib_roots:
            candidate = calib_roots[0]
            if not candidate.is_dir():
                raise SecurityError(f"Configured legacy calibration directory does not exist: {candidate}")
            calib_path = candidate

    max_file_bytes = int(file_data.get("max_dna_file_bytes", MAX_DNA_FILE_BYTES))
    max_section_bytes = int(file_data.get("max_section_parse_bytes", MAX_SECTION_PARSE_BYTES))
    if max_file_bytes <= 0 or max_section_bytes <= 0:
        raise ValueError("Resource limits must be positive integers")

    return RuntimeConfig(
        allowed_roots=tuple(combined),
        unreal_mcp_endpoint=endpoint,
        legacy_calib_dir=calib_path,
        max_dna_file_bytes=max_file_bytes,
        max_section_parse_bytes=max_section_bytes,
        extra_roots_configured=validated_extras,
    )
