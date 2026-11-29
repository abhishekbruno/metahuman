"""Environment, Unreal Engine, MetaHuman, and Codex host capability detection.

All probes are strictly read-only. This module never reads authentication
secret files (such as `~/.codex/auth.json`), never installs software, never
vendors Epic binaries, and never executes incompatible native Maya/Python
libraries inside the host MCP server process.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from typing import Any

from . import SERVER_NAME, SUPPORTED_PROTOCOL_VERSIONS, __version__
from .config import DEFAULT_ARCHETYPE_DNA_ROOT, RuntimeConfig
from .unreal_bridge import safe_probe_unreal_bridge

_OPTIONAL_CORE_MARKERS = (
    "Content/Optional",
    "Content/Optional/TextureSynthesis",
    "Content/Optional/BodyTextures",
)


def _find_ue_installations_windows() -> list[Path]:
    """Discover Unreal Engine installation roots without modifying anything."""
    candidates: list[Path] = []
    if platform.system() == "Windows":
        try:
            import winreg

            for root_hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                for subkey_path in (
                    r"SOFTWARE\EpicGames\Unreal Engine",
                    r"SOFTWARE\WOW6432Node\EpicGames\Unreal Engine",
                ):
                    try:
                        with winreg.OpenKey(root_hive, subkey_path) as key:
                            sub_count = winreg.QueryInfoKey(key)[0]
                            for idx in range(sub_count):
                                ver_name = winreg.EnumKey(key, idx)
                                with winreg.OpenKey(key, ver_name) as ver_key:
                                    try:
                                        install_dir, _ = winreg.QueryValueEx(
                                            ver_key, "InstalledDirectory"
                                        )
                                        if install_dir:
                                            candidates.append(Path(str(install_dir)))
                                    except OSError:
                                        pass
                    except OSError:
                        pass
        except ImportError:
            pass

    # Derive UE root if default archetype DNA root exists
    default_arch = Path(DEFAULT_ARCHETYPE_DNA_ROOT)
    # D:\UE_5.8\Engine\Plugins\MetaHuman\MetaHumanCoreTechLib\Content\ArchetypeDNA -> parents[4] is D:\UE_5.8
    if len(default_arch.parents) >= 5:
        derived = default_arch.parents[4]
        if (derived / "Engine").is_dir():
            candidates.append(derived)

    seen: set[Path] = set()
    unique: list[Path] = []
    for path in candidates:
        try:
            resolved = path.resolve(strict=True)
        except OSError:
            continue
        if resolved not in seen and (resolved / "Engine").is_dir():
            seen.add(resolved)
            unique.append(resolved)
    return unique


def _read_json_safe(path: Path, max_bytes: int = 262_144) -> dict[str, Any] | None:
    try:
        if not path.is_file() or path.stat().st_size > max_bytes:
            return None
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return None


def _probe_python_version_exe(exe_path: Path) -> str | None:
    if not exe_path.is_file():
        return None
    try:
        proc = subprocess.run(
            [str(exe_path), "--version"],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        out = (proc.stdout or proc.stderr or "").strip()
        return out or None
    except (OSError, subprocess.SubprocessError):
        return None


def _inspect_ue_installation(ue_root: Path) -> dict[str, Any]:
    build_ver_path = ue_root / "Engine" / "Build" / "Build.version"
    build_info = _read_json_safe(build_ver_path) or {}
    version_str = None
    if {"MajorVersion", "MinorVersion", "PatchVersion"} <= set(build_info):
        version_str = (
            f"{build_info['MajorVersion']}.{build_info['MinorVersion']}.{build_info['PatchVersion']}"
        )

    ue_py = ue_root / "Engine" / "Binaries" / "ThirdParty" / "Python3" / "Win64" / "python.exe"
    ue_py_ver = _probe_python_version_exe(ue_py)

    mh_plugins_dir = ue_root / "Engine" / "Plugins" / "MetaHuman"
    plugins: list[dict[str, Any]] = []
    if mh_plugins_dir.is_dir():
        for uplugin in sorted(mh_plugins_dir.glob("*/*.uplugin")):
            meta = _read_json_safe(uplugin) or {}
            plugins.append(
                {
                    "name": uplugin.stem,
                    "version_name": meta.get("VersionName"),
                    "enabled_by_default": meta.get("EnabledByDefault"),
                }
            )

    mh_toolset_uplugin = (
        ue_root
        / "Engine"
        / "Plugins"
        / "Experimental"
        / "Toolsets"
        / "MetaHumanGenerator"
        / "MetaHumanGenerator.uplugin"
    )
    if mh_toolset_uplugin.is_file():
        meta = _read_json_safe(mh_toolset_uplugin) or {}
        plugins.append(
            {
                "name": "MetaHumanGenerator (Experimental Toolset)",
                "version_name": meta.get("VersionName"),
                "enabled_by_default": meta.get("EnabledByDefault"),
            }
        )

    # Check Optional MetaHuman Character core content markers cleanly
    char_plugin_dir = mh_plugins_dir / "MetaHumanCharacter"
    optional_dir = char_plugin_dir / "Content" / "Optional"
    tex_synth = optional_dir / "TextureSynthesis"
    body_tex = optional_dir / "BodyTextures"
    has_ar = tex_synth.is_dir() and any(tex_synth.glob("*.ar"))
    has_body_uasset = body_tex.is_dir() and any(body_tex.glob("*.uasset"))

    archetype_dir = mh_plugins_dir / "MetaHumanCoreTechLib" / "Content" / "ArchetypeDNA"
    archetype_files = (
        sorted(p.name for p in archetype_dir.glob("*.dna") if p.is_file())
        if archetype_dir.is_dir()
        else []
    )

    return {
        "root": str(ue_root),
        "version": version_str,
        "changelist": build_info.get("Changelist"),
        "bundled_python": {
            "path": str(ue_py) if ue_py.is_file() else None,
            "version": ue_py_ver,
        },
        "metahuman_plugins": plugins,
        "optional_creator_core_data": {
            "installed": bool(optional_dir.is_dir() and has_ar and has_body_uasset),
            "optional_dir_exists": optional_dir.is_dir(),
            "texture_synthesis_ar_present": has_ar,
            "body_textures_uasset_present": has_body_uasset,
        },
        "archetype_dna_dir": str(archetype_dir) if archetype_dir.is_dir() else None,
        "archetype_dna_files": archetype_files,
    }


def _detect_maya_windows() -> dict[str, Any]:
    found_versions: list[str] = []
    if platform.system() == "Windows":
        try:
            import winreg

            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(hive, r"SOFTWARE\Autodesk\Maya") as key:
                        sub_count = winreg.QueryInfoKey(key)[0]
                        for idx in range(sub_count):
                            found_versions.append(winreg.EnumKey(key, idx))
                except OSError:
                    pass
        except ImportError:
            pass

    prog_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    autodesk_dir = prog_files / "Autodesk"
    if autodesk_dir.is_dir():
        for entry in sorted(autodesk_dir.glob("Maya*")):
            if entry.is_dir() and entry.name not in found_versions:
                found_versions.append(entry.name)

    return {
        "installed": bool(found_versions),
        "versions": sorted(set(found_versions)),
    }


def _detect_codex_host() -> dict[str, Any]:
    home = Path.home()
    codex_dir = home / ".codex"
    config_toml = codex_dir / "config.toml"
    auth_json = codex_dir / "auth.json"

    # Security boundary: check ONLY existence and file size of auth.json; NEVER read its bytes.
    auth_present = False
    auth_size = 0
    try:
        if auth_json.is_file():
            st = auth_json.stat()
            auth_present = st.st_size > 0
            auth_size = st.st_size
    except OSError:
        auth_present = False

    codex_cmd = shutil.which("codex.cmd") or shutil.which("codex")
    return {
        "codex_cli_executable": codex_cmd,
        "codex_cli_found": codex_cmd is not None,
        "config_toml_exists": config_toml.is_file(),
        "auth_json_present": auth_present,
        "auth_json_size_bytes": auth_size if auth_present else 0,
        "auth_contents_read": False,
    }


def _summarize_allowed_roots(config: RuntimeConfig) -> list[dict[str, Any]]:
    summaries: list[dict[str, Any]] = []
    for root in config.allowed_roots:
        exists = root.is_dir()
        dna_count = 0
        if exists:
            # Bounded count to avoid traversing massive trees unboundedly
            for idx, _ in enumerate(root.rglob("*.dna")):
                dna_count = idx + 1
                if dna_count >= 500:
                    break
        summaries.append(
            {
                "path": str(root),
                "exists": exists,
                "dna_file_count_capped_at_500": dna_count,
            }
        )
    return summaries


def detect_capabilities(
    config: RuntimeConfig,
    *,
    include_bridge_probe: bool = True,
) -> dict[str, Any]:
    """Detect local platform, UE, MetaHuman, DNA inspector, Maya, and bridge capabilities."""
    ue_roots = _find_ue_installations_windows()
    ue_details = [_inspect_ue_installation(r) for r in ue_roots]
    maya_info = _detect_maya_windows()
    codex_info = _detect_codex_host()
    roots_info = _summarize_allowed_roots(config)

    if include_bridge_probe:
        bridge_res = safe_probe_unreal_bridge(
            config.unreal_mcp_endpoint,
            timeout_sec=min(config.unreal_timeout_sec, 1.5),
        )
        bridge_dict = bridge_res.to_dict()
    else:
        bridge_dict = {
            "endpoint": config.unreal_mcp_endpoint,
            "reachable": None,
            "mcp_initialized": None,
            "skipped": True,
        }

    legacy_calib_configured = config.legacy_calib_dir is not None
    legacy_calib_exists = bool(config.legacy_calib_dir and config.legacy_calib_dir.is_dir())

    optional_content_ready = any(
        u["optional_creator_core_data"]["installed"] for u in ue_details
    )
    bridge_live = bool(bridge_dict.get("mcp_initialized"))
    metahuman_toolset_live = bool(bridge_dict.get("metahuman_toolset_present"))

    return {
        "server": {
            "name": SERVER_NAME,
            "version": __version__,
            "transport": "stdio",
            "supported_mcp_protocols": list(SUPPORTED_PROTOCOL_VERSIONS),
            "mode": "read_only",
        },
        "host": {
            "os": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python_version": platform.python_version(),
            "python_executable": sys.executable,
            "python_312_or_newer": sys.version_info >= (3, 12),
        },
        "security": {
            "allowed_roots": roots_info,
            "loopback_bridge_endpoint": config.unreal_mcp_endpoint,
            "max_dna_file_bytes": config.max_dna_file_bytes,
            "max_section_parse_bytes": config.max_section_parse_bytes,
        },
        "adapters": {
            "native_dna_inspector": {
                "available": True,
                "dependency_free": True,
                "supported_dna_versions": "2.1 (legacy SectionLookupTable) and 2.2-2.8 (IndexTable)",
                "verified_real_samples": "UE 5.8.4 ArchetypeDNA (v2.5)",
                "semantic_riglogic_available": False,
            },
            "unreal_bridge": bridge_dict,
            "legacy_dna_calibration": {
                "configured": legacy_calib_configured,
                "directory_exists": legacy_calib_exists,
                "maya_required_for_full_runtime": True,
                "maya": maya_info,
                "isolated_from_server_process": True,
            },
        },
        "unreal_installations": ue_details,
        "codex_host": codex_info,
        "capability_matrix": {
            "supported_now": [
                "dna_binary_inspection_v2_1_through_v2_8",
                "dna_structural_validation",
                "approved_root_dna_asset_listing",
                "environment_and_capability_detection",
                "loopback_unreal_bridge_probing",
            ],
            "conditional_or_unavailable": {
                "live_unreal_editor_queries": (
                    "available" if bridge_live else "blocked_unreal_editor_mcp_offline"
                ),
                "unreal_metahuman_generator_toolset": (
                    "available"
                    if metahuman_toolset_live
                    else (
                        "blocked_optional_core_data_missing"
                        if not optional_content_ready
                        else "blocked_unreal_editor_mcp_offline"
                    )
                ),
                "riglogic_full_semantic_evaluation": "unavailable_in_arc_02_pure_python_mode",
                "legacy_maya_dnacalib_execution": (
                    "blocked_maya_not_installed"
                    if not maya_info["installed"]
                    else "isolated_requires_explicit_config_arc_03"
                ),
                "dna_write_or_calibration_mutations": "out_of_scope_for_arc_02_read_only",
            },
        },
    }


def get_status(
    config: RuntimeConfig,
    *,
    include_bridge_probe: bool = True,
) -> dict[str, Any]:
    """Return concise operational status for `metahuman_status`."""
    caps = detect_capabilities(config, include_bridge_probe=include_bridge_probe)
    ue_versions = [u["version"] or u["root"] for u in caps["unreal_installations"]]
    bridge = caps["adapters"]["unreal_bridge"]
    return {
        "status": "ok",
        "server": caps["server"],
        "python": caps["host"]["python_version"],
        "allowed_root_count": len(caps["security"]["allowed_roots"]),
        "existing_allowed_roots": [
            r["path"] for r in caps["security"]["allowed_roots"] if r["exists"]
        ],
        "unreal_installations": ue_versions,
        "unreal_bridge": {
            "endpoint": bridge.get("endpoint"),
            "reachable": bridge.get("reachable"),
            "mcp_initialized": bridge.get("mcp_initialized"),
            "metahuman_toolset_present": bridge.get("metahuman_toolset_present", False),
            "error": bridge.get("error"),
        },
        "native_dna_inspector_ready": True,
        "maya_installed": caps["adapters"]["legacy_dna_calibration"]["maya"]["installed"],
        "codex_auth_present": caps["codex_host"]["auth_json_present"],
        "codex_cli_found": caps["codex_host"]["codex_cli_found"],
        "read_only_enforced": True,
    }
