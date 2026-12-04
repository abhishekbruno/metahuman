# MetaHuman Extension Phased Roadmap (`ROADMAP.md`)

**Scope Status:** **ARC 01 complete. ARC 02 & ARC 02.1 complete.** ARC 03 has NOT started.

---

## Milestone Overview

```
[ARC 01: Audit & Architecture]  (CURRENT - COMPLETE)
       |
       v
[ARC 02: Read-Only Local Stdio MCP & Native DNA Inspector]  (COMPLETE)
       |
       v
[ARC 02.1: CI, Security & Integration Hardening]         (COMPLETE)
       |
       +---> [ARC 03: Modern UE 5.8 Bridge & Optional Editor Toolset]
       |
       +---> [ARC 04: Isolated Legacy DNACalib Worker (UE <= 5.5 / v2.1)]
       |
       v
[ARC 05: Optional DCC (Maya / MetaHuman for Maya) & Guarded Writes]
```

---

## ARC 01 — Audit & Architecture *(Current Scope — Complete)*
- **Deliverables:** `ARCHITECTURE.md`, `COMPATIBILITY.md`, `API_INVENTORY.md`, `SECURITY.md`, `LICENSE_COMPLIANCE.md`, `ROADMAP.md`, `ARC_01_REPORT.md`.
- **Invariants Verified:** Existing bridge (`D:\work\unreal-codex-mcp-integration`, 225/225 unit tests) untouched; zero Unreal assets modified; zero proprietary files redistributed; UE 5.8.4, Codex `0.171.0`, Python `3.12.10`/`3.11.8`, and `MetaHuman-DNA-Calibration` (`8297ff1`) audited.

---

## ARC 02 — Read-Only Local Stdio MCP & Native DNA Inspector *(Complete — 2026-11-29)*
**Goal:** Ship a standalone, zero-dependency (Python 3.12 stdlib) local `stdio` MCP server (`metahuman-mcp`) implementing all 5 initial read-only contracts cleanly without modifying `D:\work\unreal-codex-mcp-integration`.

- **Scope & Components:**
  1. `server.py` / `tools.py`: Stdio JSON-RPC 2.0 MCP server (`initialize`, `tools/list`, `tools/call`) registered in `.codex/config.toml` (`[mcp_servers."metahuman-mcp"]`), running inside Codex's local stdio context without probing authentication files.
  2. `native_dna_inspector.py`: Clean-room pure-Python binary `.dna` reader supporting both legacy `FileVersion 2.1` (`SectionLookupTable` + `"AND"` EOF) and modern `FileVersion 2.2–2.8` (`IndexTable` layer metadata + bounded offset checks + `desc` descriptor extraction).
  3. `capability_detector.py`: Windows x64 probe for UE 5.6+/5.8, MetaHuman plugins, `IsOptionalMetaHumanContentInstalled` filesystem markers (`Optional/TextureSynthesis/*.ar`, `Optional/BodyTextures/*.uasset`), Python runtimes, Maya, user-configured `MetaHuman-DNA-Calibration`, and live `unreal-mcp` loopback status.
  4. **Initial 5 Read-Only Tools:** `metahuman_detect_capabilities`, `metahuman_status`, `metahuman_list_assets`, `metahuman_inspect_dna`, `metahuman_validate_dna`.
  5. **Security & Path Guards:** Canonical realpath containment, UNC/ADS/symlink escape rejection, bounded `.dna` reading, offline unit test suite (including non-destructive read-only tests against `D:\UE_5.8\Engine\Plugins\MetaHuman\MetaHumanCoreTechLib\Content\ArchetypeDNA\*.dna` if present).
- **Pre-ARC-02 Requirements:**
  - User approval to begin ARC 02 implementation in `d:\work\metahuman\`.
  - Confirm default allowlisted `.dna` search/inspection roots (e.g., workspace/project folder + read-only `Engine/Plugins/MetaHuman`).

---

## ARC 03 — Modern UE 5.8 Bridge Adapter & Optional Editor Toolset
**Goal:** Enable programmatic read/export/assembly workflows for **UE 5.6+ / 5.8.4** `UMetaHumanCharacter`, `UDNAAsset`, and `UMetaHumanAssetManager` assets over the loopback bridge.

- **Pre-ARC-03 Blockers / Prerequisites:**
  1. **Install *MetaHuman Creator Core Data*** via Epic Games Launcher for `UE_5.8` (required for `IsOptionalMetaHumanContentInstalled() == True`, `MetaHumanGenerator` toolset registration, skin texture synthesis, and default body textures).
  2. **Project Plugin Configuration (explicit user approval):** Enable `MetaHumanCharacter`, `MetaHumanGenerator` (or optional custom `MetaHumanBridgeToolset`), and `PythonScriptPlugin` in target `.uproject` (e.g., `UnrealCodexTest.uproject` or a dedicated test `.uproject`), backed up via `configure.py`.
  3. **Live Unreal Editor Verification:** Launch `UnrealEditor.exe` on `127.0.0.1:8000` and verify two-factor identity + `MetaHumanToolset` discovery via `UnrealSession`.
- **Planned Scope:**
  - Read-only / export bridge wrappers around `UMetaHumanAssetManager` (`FindAssetsForPackaging`, `UpdateAssetDependencies`), `UMetaHumanCharacterExportBlueprintLibrary` (`ExportDNA`, `ExportGeometry`), and `MetaHumanToolset` (`begin_edit`/`end_edit` with guaranteed cleanup).

---

## ARC 04 — Isolated Legacy DNA Calibration Worker (`UE <= 5.5` / `FileVersion 2.1`)
**Goal:** Support legacy `FileVersion 2.1` `.dna` inspection and calibration commands for UE <= 5.5 rigs without polluting host Python `3.12` or redistributing Epic code.

- **Pre-ARC-04 Blockers / Prerequisites:**
  1. User-supplied local checkout of `MetaHuman-DNA-Calibration` (with Git LFS files pulled) acknowledging Epic's *MetaHuman DNA Calibration License Agreement*.
  2. User-installed compatible runtime: Python `3.10` (for `lib/Maya2024/windows`) or Python `3.9` / `3.7` / Autodesk Maya `2022–2024` `mayapy` (or CMake + SWIG + MSVC build of `PyDNA`/`PyDNACalib` for Python `3.12`, noting `cmake`/`swig`/`cl` are currently absent from `PATH`).
- **Planned Scope:**
  - Out-of-process `subprocess.run(..., shell=False)` JSON-over-stdio worker with `os.add_dll_directory` isolation, Win32 Job Object / timeout cleanup, mandatory pre-mutation `.dna` backup, and mandatory rig integrity validation (`neck_01`, `neck_02`, `FACIAL_C_FacialRoot` preservation).

---

## ARC 05 — Optional DCC & Guarded Authoring Workflows
- **Pre-ARC-05 Prerequisites:** Installed Autodesk Maya (`2022–2024` for legacy `dna_viewer`, or current Maya + Fab *MetaHuman for Maya* plugin for UE 5.6+), plus `EditorStateGuard`-style confirmation gates for any asset/rig writes.
- **Planned Scope:** Guarded `set_body_shape`/`set_skin_tone`/`set_eye_color`, `ImportFromFaceDna`/`ImportBodyWholeRig`, `BuildMetaHuman`, and optional Maya FBX export (`mayapy` isolated subprocess).
