# MetaHuman Extension Architecture (`ARC 01`)

**Target Platform:** Windows 10/11 x64 (`x86_64`)  
**Target Engine:** Unreal Engine 5.6+ (Installed & Verified: **UE 5.8.4**, CL `58902052`, `D:\UE_5.8`)  
**Existing Bridge Audited:** `D:\work\unreal-codex-mcp-integration`  
**Reference Calibration Repo:** `https://github.com/woofyroblex/MetaHuman-DNA-Calibration.git` (v1.3.1, commit `8297ff1`)  
**Scope:** ARC 01 Audit & Architecture only (no bridge modifications, no asset changes, no runtime implementation).

---

## 1. Existing Unreal–Codex Bridge Audit

### 1.1 Transport, Session & Lifecycle Architecture
Audited across [README.md](file:///D:/work/unreal-codex-mcp-integration/README.md), [architecture.md](file:///D:/work/unreal-codex-mcp-integration/docs/architecture.md), [CROSS_PLATFORM_ARCHITECTURE.md](file:///D:/work/unreal-codex-mcp-integration/docs/integration/CROSS_PLATFORM_ARCHITECTURE.md), and `scripts/`:

- **Codex Integration & Packaging:**
  - Global Codex config (`%USERPROFILE%\.codex\config.toml`) registers `[mcp_servers.unreal-mcp]` at `url = "http://127.0.0.1:8000/mcp"`, alongside enabled local plugins `unreal-codex-bridge@unreal-local` (cached in `%USERPROFILE%\.codex\plugins\cache\unreal-local\unreal-codex-bridge\1.0.0`) and `unreal-codex@unreal-codex-integration` (`%USERPROFILE%\.codex\local-marketplaces\unreal-codex-integration`). Note: `[marketplaces.unreal-local].source` points to non-existent `D:\newpproject\unreal-codex-bridge`, whereas the active repo resides at `D:\work\unreal-codex-mcp-integration` (and a secondary copy at `D:\work\newpproject\unreal-codex-bridge`).
  - `codex mcp list --json` confirms `unreal-mcp` (`type: streamable_http`, `enabled: true`) is registered via Codex CLI `0.171.0` (`codex.cmd`) and Codex Desktop `26.1120.6357.0`.
- **MCP Transport ([bridge_mcp.py](file:///D:/work/unreal-codex-mcp-integration/scripts/bridge_mcp.py)):**
  - Pure standard-library Python sequential Streamable HTTP + SSE client (`urllib.request`) speaking JSON-RPC 2.0 (`protocolVersion`: `2025-11-25`, `2025-06-18`, `2025-03-26`, `2024-11-05`) with `Mcp-Session-Id`.
  - Strict loopback enforcement (`validate_endpoint` accepts `localhost` / IP loopback HTTP only, no credentials/query/fragments) and `NoRedirect` handler.
- **Session, Toolset Discovery & Identity Verification ([unreal_session.py](file:///D:/work/unreal-codex-mcp-integration/scripts/unreal_session.py)):**
  - Discovers Epic's 3 meta-tools (`list_toolsets`, `describe_toolset`, `call_tool`) exposed by `ModelContextProtocol` (`bEnableToolSearch`).
  - Supports lazy on-demand `load_toolset` and recursive JSON-schema validation (`validate_inputs`).
  - Enforces **two-factor project identity verification** before editor mutations: (1) Windows `Get-NetTCPConnection` + `Win32_Process` CIM check confirming `UnrealEditor.exe` and unique `.uproject` CLI path; (2) `LogsToolset.GetLogEntries` regex verification of `Running engine for game:` and `Engine Version: 5.8.`.
- **Lifecycle, Config & Safety Guards:**
  - [editor_lifecycle.py](file:///D:/work/unreal-codex-mcp-integration/scripts/editor_lifecycle.py) + [windows.py](file:///D:/work/unreal-codex-mcp-integration/scripts/platform_adapter/windows.py) implement `detect`, `prepare`, `launch`, `connect`, `doctor`, `status`, `uninstall`.
  - [configure.py](file:///D:/work/unreal-codex-mcp-integration/scripts/configure.py) and [install.py](file:///D:/work/unreal-codex-mcp-integration/scripts/install.py) perform backed-up updates (`.backup-<timestamp>`) and reject non-loopback `DefaultBindAddress` / `ListenerOverrides` via `guard_listener_overrides`.
  - [editor_state_guard.py](file:///D:/work/unreal-codex-mcp-integration/scripts/editor_state_guard.py), `level_transaction.py`, and `auto_save_manager.py` enforce PIE checks, `/Game/` ownership, and save-before-load journaling.
  - **Offline Baseline Verification:** `python -m unittest discover -s tests -p "test_*.py"` in `D:\work\unreal-codex-mcp-integration` passed **225 tests in 7.731s** (ExitCode `0`). Live editor connectivity (`127.0.0.1:8000`) was offline during ARC 01.

### 1.2 UE 5.8 Native Tool Registration & MetaHuman Gap
- UE 5.8's `ToolsetRegistry` supports two registration paths (documented in [create-toolset SKILL.md](file:///D:/work/unreal-codex-mcp-integration/skills/create-toolset/SKILL.md)):
  1. **C++:** Subclass `UToolsetDefinition` with static `UFUNCTION(meta = (AICallable))` methods registered via `UToolsetRegistry::RegisterToolsetClass`.
  2. **Python:** `@unreal.uclass()` subclassing `unreal.ToolsetDefinition` with `@toolset_registry.tool_call` static methods registered via `unreal.ToolsetRegistry.register_toolset_class`.
- **Critical Finding:** `AllToolsets.uplugin` (`D:\UE_5.8\Engine\Plugins\Experimental\Toolsets\AllToolsets\AllToolsets.uplugin`) aggregates 21 toolset plugins (53 toolsets / 832 tools documented in [ARC02_API_CAPABILITIES.md](file:///D:/work/unreal-codex-mcp-integration/docs/ARC02_API_CAPABILITIES.md)), **excluding** `MetaHumanGenerator.uplugin` (`EnabledByDefault: false`, `IsExperimentalVersion: true`).
- Furthermore, `MetaHumanGenerator` ([init_unreal.py](file:///D:/UE_5.8/Engine/Plugins/Experimental/Toolsets/MetaHumanGenerator/Content/Python/init_unreal.py)) refuses to register `MetaHumanToolset` unless both `MetaHumanCharacterEditorSubsystem` AND `IsOptionalMetaHumanContentInstalled()` succeed. Currently, optional MetaHuman Core Data (`Content/Optional`) is absent on this host.
- `EditorToolset.ProgrammaticExecutionToolset` ([programmatic.py](file:///D:/UE_5.8/Engine/Plugins/Experimental/Toolsets/EditorToolset/Content/Python/editor_toolset/toolsets/programmatic.py)) restricts imports to `{'json','math','datetime','copy','re','time'}` and **blocks `import unreal`**, meaning MetaHuman Python subsystems cannot be invoked through `unreal-mcp` unless exposed via dedicated `ToolsetRegistry` methods.

---

## 2. Target MetaHuman Extension Architecture

The MetaHuman extension is designed as a **standalone, sibling local `stdio` MCP server (`metahuman-mcp`)** packaged cleanly alongside (and without modifying) the functioning `unreal-codex-mcp-integration` bridge.

```
+-----------------------------------------------------------------------------+
|                        OpenAI Codex Client (Local)                          |
|            Codex CLI 0.171.0 / Codex Desktop 26.1120.6357.0 (Local)         |
+---------------------+-----------------------------------+-------------------+
                      | stdio (JSON-RPC 2.0)              | Streamable HTTP
                      v                                   | (127.0.0.1:8000/mcp)
+---------------------------------------------+           |
|      metahuman-mcp (Host Python 3.12+)      |           |
|  - Stdio MCP Server (stdlib JSON-RPC 2.0)   |           |
|  - Capability & Runtime Detector            |           |
|  - Path, Resource & Integrity Guards        |           |
+---+--------------------+----------------+---+           |
    |                    |                |               |
    v                    v                v               v
+-------------+  +---------------+  +---------------+  +----------------------+
| Pure-Python |  | Modern Unreal |  | Legacy Calib  |  | Existing unreal-mcp  |
| DNA Binary  |  | Adapter       |  | Subprocess    |  | (UnrealSession HTTP) |
| Inspector   |  | (UE 5.6+/5.8) |  | Worker        |  |   +                  |
| (v2.1-v2.8) |  |               |  | (DNA v2.1 /   |  | UE 5.8.4 Editor      |
| Zero Epic   |  | Uses loopback |  | Py 3.7-3.10 / |  | - AssetTools         |
| Binaries    |  | UnrealSession |  | User Repo)    |  | - SkeletalMeshTools  |
+-------------+  | + Optional    |  +-------+-------+  | - ObjectTools        |
                 | UE Toolset    |          |          | - Optional ARC-03    |
                 +-------+-------+          |          |   MetaHumanBridge    |
                         |                  v          |   Toolset            |
                         |          +---------------+  +----------+-----------+
                         |          | Optional Maya |             |
                         |          | DCC Worker    |             |
                         |          | (mayapy)      |             |
                         |          +---------------+             |
                         +----------------------------------------+
```

### 2.1 Transport & Authentication Strategy
- **`metahuman-mcp` uses local `stdio` transport:** Registered in `.codex/config.toml` under `[mcp_servers.metahuman-mcp]` (`command = "python"`, `args = [...]`).
- **Existing Codex Authentication Only:** `stdio` runs directly as a child process spawned by the authenticated local Codex CLI/Desktop user session. `metahuman-mcp` never probes or reads Codex auth files; no API keys, OAuth tokens, external cloud endpoints, or additional network ports are created.
- **No Duplication of `unreal-mcp`:** Live Unreal Editor calls reuse `bridge_mcp.Client` + `UnrealSession` over `127.0.0.1:8000/mcp` (read-only client connection), preserving all existing loopback and two-factor process-identity invariants.

### 2.2 Isolated Adapter Design

| Adapter | Responsibility | Execution Boundary | Target Versions | Host Status (ARC 01) |
| :--- | :--- | :--- | :--- | :--- |
| **`NativeDnaInspector`** | Pure-Python binary `.dna` header, `FileVersion`, `SectionLookupTable` (`2.1`), `IndexTable` (`2.2–2.8`), layer bounds, and structural validation | In-process (Host Python 3.12, stdlib `struct` only) | DNA `v2.1` and `v2.2–v2.8` (UE 5.0–5.8+) | **Ready to implement (ARC 02)** |
| **`ModernUnrealAdapter`** | UE 5.6+ / 5.8.4 MetaHuman discovery, `AssetTools`/`SkeletalMeshTools` inspection, optional `MetaHumanToolset` & future `MetaHumanBridgeToolset` dispatch | Loopback HTTP MCP (`127.0.0.1:8000/mcp`) + optional headless `UnrealEditor-Cmd.exe` | UE 5.6+ (Target: **UE 5.8.4**) | **Engine present; Core Data & Editor offline** |
| **`LegacyDnaCalibAdapter`** | Wraps user-installed `MetaHuman-DNA-Calibration` (`dna` / `dnacalib`) for legacy `FileVersion 2.1` inspection/calibration | Isolated subprocess (`shell=False`, Py 3.7/3.9/3.10 or `mayapy` only) | UE <= 5.5 (`FileVersion 2.1`, DNA `7.1.0`, DNACalib `6.8.0`) | **BLOCKED (No Py 3.7–3.10 / no repo installed)** |
| **`MayaDccAdapter`** | Optional `dna_viewer` or Fab *MetaHuman for Maya* orchestration | Isolated `mayapy` subprocess (`maya.standalone`) | Maya 2022–2024 (`dna_viewer`) or Fab plugin | **UNAVAILABLE (Maya not installed)** |

### 2.3 Integration Boundaries
1. **Non-Invasive Extension:** No edits to `D:\work\unreal-codex-mcp-integration`; `metahuman-mcp` imports or mirrors only minimal loopback/identity contract helpers without altering existing `unreal-mcp` behavior or schemas.
2. **Clean-Room Repository Boundary:** Zero Epic binaries (`.dll`, `.pyd`, `.mll`), `.dna` assets, or Epic C++/Python code copied into `metahuman-mcp`.
3. **Runtime Isolation Boundary:** Host Python 3.12 (`metahuman-mcp`) never loads `python311.dll` (UE 5.8) or `python37/39/310` `_py3dna.pyd` / `_py3dnacalib.pyd` extensions in-process. Cross-runtime calls cross a strict JSON-over-stdio/file IPC boundary via `subprocess.run(..., shell=False)`.
4. **Read-Only First (ARC 01–02):** Initial 5 MCP tools are strictly `readOnlyHint: true` and cannot mutate `.uasset`, `.umap`, `.dna`, or project configuration files.

---

## 3. Initial MCP Tool Contracts (ARC 02 Target)

All 5 tools expose strict JSON Schemas, `annotations: {"readOnlyHint": true, "destructiveHint": false}`, and deterministic structured JSON responses.

### 3.1 `metahuman_detect_capabilities`
- **Purpose:** Probes host OS/arch, installed UE 5.6+/5.8 engines, MetaHuman plugins, optional MetaHuman Core Data, Python runtimes, Autodesk Maya, optional user-configured `MetaHuman-DNA-Calibration`, and `unreal-mcp` reachability.
- **Inputs:** `{ "engine_path": "optional string", "project_path": "optional string (.uproject)", "legacy_calib_path": "optional string", "mcp_endpoint": "optional loopback URL (default http://127.0.0.1:8000/mcp)" }`
- **Outputs:** `{ "host": {...}, "unreal": {"version", "path", "metahuman_plugins": {...}, "optional_core_data_installed": bool}, "legacy_calibration": {"configured": bool, "compatible_python": string|null, "supported_dna_versions": ["2.1"]}, "maya": {"installed": bool, "versions": []}, "adapters": {"native_dna_inspector": "available", "modern_unreal": "available|degraded|offline", "legacy_dna_calib": "available|blocked", "maya_dcc": "unavailable"}, "blockers": [...] }`

### 3.2 `metahuman_status`
- **Purpose:** Returns live readiness of `metahuman-mcp`, optional `unreal-mcp` connection + two-factor editor identity, active `.uproject` MetaHuman plugin status, and registered toolsets (e.g., whether `MetaHumanToolset` is active).
- **Inputs:** `{ "project_path": "optional string", "mcp_endpoint": "optional loopback URL" }`
- **Outputs:** `{ "server": {"transport": "stdio", "codex_auth_present": bool}, "unreal_bridge": {"tcp_listening": bool, "identity_verified": bool, "project": string|null, "engine_version": string|null, "metahuman_toolset_loaded": bool}, "warnings": [...] }`

### 3.3 `metahuman_list_assets`
- **Purpose:** Discovers MetaHuman assets (`MetaHumanCharacter`, `UDNAAsset` / `UDNA`, `SkeletalMesh`, `MetaHumanIdentity`, `MetaHumanPerformance`, `MetaHumanWardrobeItem`) in `/Game/` (via `unreal-mcp` `AssetTools.find_assets` when live) and/or `.dna` files under allowlisted filesystem directories (read-only).
- **Inputs:** `{ "scope": "project|filesystem|both", "folder_path": "optional /Game/... or allowlisted dir", "asset_types": "optional array", "limit": "integer (default 100, max 500)" }`
- **Outputs:** `{ "source": "live_mcp|filesystem_scan|hybrid", "assets": [{"path", "kind", "dna_file_version": string|null, "size_bytes": int|null}], "truncated": bool }`

### 3.4 `metahuman_inspect_dna`
- **Purpose:** Read-only metadata and layer/schema inspection of a `.dna` file. Routes `v2.1` and `v2.2–v2.8` headers/index tables through `NativeDnaInspector`; optionally delegates deep `v2.1` geometry/behavior summary to `LegacyDnaCalibAdapter` only if explicitly requested and available.
- **Inputs:** `{ "dna_path": "string (validated inside allowlisted root)", "mode": "header|layers|summary (default header)", "adapter": "auto|native|legacy (default auto)" }`
- **Outputs:** `{ "path": string, "size_bytes": int, "sha256": string, "magic": "DNA", "file_version": "2.5", "format_generation": "legacy_2_1|modern_indexed", "endianness": "big_endian_header", "layer_count": int, "layers": [{"id", "version", "offset", "size"}], "descriptor": {...}, "unsupported_for_legacy_calib": bool }`

### 3.5 `metahuman_validate_dna`
- **Purpose:** Performs non-destructive structural, version-compatibility, bounds, and rig-safety validation on a `.dna` file without loading arbitrary untrusted C++ memory allocations.
- **Inputs:** `{ "dna_path": "string", "target_engine_version": "string (default '5.8')", "strict": "boolean (default true)" }`
- **Outputs:** `{ "valid": bool, "file_version": string, "compatible_with_target": bool, "compatible_with_legacy_calib": bool, "checks": [{"id", "status": "PASS|WARN|FAIL", "detail"}], "errors": [...] }`
