# ARC 01 Report — MetaHuman Extension: Audit & Architecture

**Date:** 2026-11-29  
**Target Environment:** Windows x64 (`AMD64`)  
**Scope:** ARC 01 only (Audit & Architecture). No ARC 02 implementation, no bridge edits, no Unreal asset mutations, and no unapproved installations or proprietary redistribution performed.

---

## 1. Executive Verdict

- **ARC 01 Audit & Architecture Verdict:** **`PASS`** (All 7 deliverables authored, environment & repository audited with direct evidence, programmatic APIs verified from source, clear integration & security boundaries established).
- **Host Runtime Readiness for Future MetaHuman Features (ARC 02–05):** **`PARTIAL`**
  - **Ready for ARC 02 (Offline Stdio MCP & Native DNA Inspector):** Host Python `3.12.10`, Codex CLI `0.171.0` + Codex Desktop `26.1120.6357.0` with local `~/.codex/auth.json`, and UE `5.8.4` (`D:\UE_5.8`) with 3 real `v2.5` archetype `.dna` files are present.
  - **Blocked for Modern UE `MetaHumanCharacter` / `MetaHumanGenerator` Execution (ARC 03):** *MetaHuman Creator Core Data* (`Content/Optional/TextureSynthesis/*.ar`, `Content/Optional/BodyTextures/*.uasset`) is **not installed**; `UnrealEditor.exe` (`unreal-mcp` at `127.0.0.1:8000`) was offline during audit.
  - **Blocked for Legacy `MetaHuman-DNA-Calibration` & Maya Workflows (ARC 04–05):** Autodesk Maya is **not installed**; Python `3.7/3.9/3.10` required by prebuilt `_py3dna.pyd` / `_py3dnacalib.pyd` is **not installed**; `cmake`/`swig`/`cl` are not on `PATH`; and `MetaHuman-DNA-Calibration` v1.3.1 (`DNA 7.1.0`) is **incompatible with UE 5.6+ / 5.8 `.dna` (`FileVersion 2.5`)**.

---

## 2. Supporting Evidence Summary

1. **Existing Unreal–Codex Bridge ([D:\work\unreal-codex-mcp-integration](file:///D:/work/unreal-codex-mcp-integration)):**
   - Inspected [bridge_mcp.py](file:///D:/work/unreal-codex-mcp-integration/scripts/bridge_mcp.py), [unreal_session.py](file:///D:/work/unreal-codex-mcp-integration/scripts/unreal_session.py), [editor_lifecycle.py](file:///D:/work/unreal-codex-mcp-integration/scripts/editor_lifecycle.py), [windows.py](file:///D:/work/unreal-codex-mcp-integration/scripts/platform_adapter/windows.py), [configure.py](file:///D:/work/unreal-codex-mcp-integration/scripts/configure.py), [install.py](file:///D:/work/unreal-codex-mcp-integration/scripts/install.py), [doctor.py](file:///D:/work/unreal-codex-mcp-integration/scripts/doctor.py), [editor_state_guard.py](file:///D:/work/unreal-codex-mcp-integration/scripts/editor_state_guard.py), [architecture.md](file:///D:/work/unreal-codex-mcp-integration/docs/architecture.md), and [ARC02_API_CAPABILITIES.md](file:///D:/work/unreal-codex-mcp-integration/docs/ARC02_API_CAPABILITIES.md).
   - Verified existing unit test suite unmodified: `python -m unittest discover -s tests -p "test_*.py"` -> **225 tests passed in 7.731s** (ExitCode `0`).
   - Verified `~/.codex/config.toml` and `cmd /c codex mcp list --json`: `unreal-mcp` (`streamable_http`, `http://127.0.0.1:8000/mcp`) enabled; port `8000` currently closed (editor offline). Noted stale `D:\newpproject\unreal-codex-bridge` path in `[marketplaces.unreal-local]`.
2. **Installed Unreal Engine 5.8.4 & MetaHuman Plugins (`D:\UE_5.8`):**
   - Verified [Build.version](file:///D:/UE_5.8/Engine/Build/Build.version): `5.8.4`, CL `58902052`, branch `++UE5+Release-5.8`, embedded Python `3.11.8` (`D:\UE_5.8\Engine\Binaries\ThirdParty\Python3\Win64\python.exe`).
   - Verified MetaHuman plugins present: `MetaHumanCharacter` (`1.0.0`, Beta, disabled by default), `MetaHumanSDK` (`1.0`, enabled by default), `MetaHumanAnimator` (`5.0.0`), `MetaHumanCalibrationProcessing`, `MetaHumanCoreTechLib`, `MetaHumanCoreML`, `MetaHumanCrowd`, `MetaHumanLiveLink`, `MetaHumanAnimationTools`, plus `RigLogic` (`13.2.5` / `RL 13.2.9` / `DNA 10.1.6`), `DNACalib` (`6.16.3`), `GeneSplicer` (`10.1.3`), and experimental `MetaHumanGenerator` toolset (`1.0`, excluded from `AllToolsets.uplugin`).
   - Verified blocker in [MetaHumanCharacterEditorModule.cpp](file:///D:/UE_5.8/Engine/Plugins/MetaHuman/MetaHumanCharacter/Source/MetaHumanCharacterEditor/Private/MetaHumanCharacterEditorModule.cpp): `IsOptionalMetaHumanContentInstalled()` checks `Content/Optional/TextureSynthesis/*.ar` and `BodyTextures/*.uasset`; `Content/Optional` does not exist on disk (`False`), and Epic Launcher manifest `UE_5.8` shows `Selective: {}`.
   - Inspected binary headers of UE 5.8 archetype `.dna` files in `D:\UE_5.8\Engine\Plugins\MetaHuman\MetaHumanCoreTechLib\Content\ArchetypeDNA\`: `SKM_Face.dna` (`11,200,323` B), `SKM_Body.dna` (`4,192,480` B), and `body_head_combined.dna` (`6,722,748` B) are all `FileVersion 2.5` with 9 `IndexTable` layers (`desc`, `defn`, `bhvr`, `geom`, `mlbh`, `rbfb`, `rbfe`, `jbmd`, `twsw`).
3. **Reference Repo (`https://github.com/woofyroblex/MetaHuman-DNA-Calibration.git`, commit `8297ff1`, v1.3.1):**
   - Confirmed `DNA_VERSION_STRING "7.1.0"`, `DNAC_VERSION_STRING "6.8.0"`, `FileVersion 2.1`-only enforcement in `dnacalib/DNACalib/src/dna/DNA.h`, SWIG bindings (`PyDNA`, `PyDNACalib`, `SPyUS`) prebuilt for Maya 2022–2024 (`py3.7`, `py3.9`, `py3.10`), and Maya-coupled `dna_viewer`.
   - Confirmed `README.md` explicitly states UE 5.6+ characters are **unsupported** (directing users to Epic's *MetaHuman for Maya* on Fab).
   - Confirmed proprietary **MetaHuman DNA Calibration License Agreement** (`LICENSE`): Internal Production License only; **distribution prohibited**.

---

## 3. Acceptance Criteria Verification

| Acceptance Criterion | Status | Evidence |
| :--- | :---: | :--- |
| Evidence-backed dependency & compatibility matrix | **PASS** | [COMPATIBILITY.md](file:///d:/work/metahuman/COMPATIBILITY.md) |
| Verified API inventory (no invented APIs) | **PASS** | [API_INVENTORY.md](file:///d:/work/metahuman/API_INVENTORY.md) |
| Clear integration boundaries | **PASS** | [ARCHITECTURE.md](file:///d:/work/metahuman/ARCHITECTURE.md), [SECURITY.md](file:///d:/work/metahuman/SECURITY.md) |
| No modifications to existing Unreal assets | **PASS** | Read-only inspection only; zero `.uasset`/`.umap` edits |
| No changes to functioning bridge | **PASS** | `D:\work\unreal-codex-mcp-integration` untouched; 225/225 unit tests pass |
| No unapproved installs or proprietary redistribution | **PASS** | Zero packages installed; [LICENSE_COMPLIANCE.md](file:///d:/work/metahuman/LICENSE_COMPLIANCE.md) |
| Explicit reporting of unsupported features & blockers | **PASS** | [COMPATIBILITY.md](file:///d:/work/metahuman/COMPATIBILITY.md), [API_INVENTORY.md](file:///d:/work/metahuman/API_INVENTORY.md), Section 1 & 5 below |
| Scope: ARC 01 only; no false runtime claims | **PASS** | All live editor operations explicitly marked offline / `NOT TESTED` |

---

## 4. Deliverables

- [ARCHITECTURE.md](file:///d:/work/metahuman/ARCHITECTURE.md) — Bridge audit, modular `stdio` MCP + 4-adapter architecture, initial 5 tool contracts.
- [COMPATIBILITY.md](file:///d:/work/metahuman/COMPATIBILITY.md) — Host environment, UE 5.8 plugins, DNA `v2.1` vs `v2.2–v2.8` binary matrix, Python/Maya matrix.
- [API_INVENTORY.md](file:///d:/work/metahuman/API_INVENTORY.md) — Header-verified UE 5.8 (`MetaHumanCharacter`, `MetaHumanGenerator`, `MetaHumanSDK`, `RigLogic`, `DNACalib`, `MetaHumanAnimator`) and legacy `MetaHuman-DNA-Calibration` APIs.
- [SECURITY.md](file:///d:/work/metahuman/SECURITY.md) — Auth, loopback/identity guards, path validation, DNA bounds checks, backup/rollback, rig integrity, subprocess isolation, resource limits.
- [LICENSE_COMPLIANCE.md](file:///d:/work/metahuman/LICENSE_COMPLIANCE.md) — MIT vs Epic *MetaHuman DNA Calibration License* vs UE EULA vs Autodesk/Fab rules.
- [ROADMAP.md](file:///d:/work/metahuman/ROADMAP.md) — Phased ARC 02–05 execution plan & gates.
- [ARC_01_REPORT.md](file:///d:/work/metahuman/ARC_01_REPORT.md) — This report.

---

## 5. Unsupported Features, Blockers & Next ARC Requirements

- **Unsupported in `MetaHuman-DNA-Calibration`:** Any UE 5.6+ / 5.8 `.dna` file (`FileVersion >= 2.2`, including `v2.5` archetype DNAs) fails `Version{2, 1}` validation; `JSONStreamReader` is documented broken upstream; `dna_viewer` requires Maya.
- **Unverified at Runtime (Not Executed in ARC 01):** Live `unreal-mcp` (`127.0.0.1:8000`) handshake, `AssetTools`/`SkeletalMeshTools` queries, and UE 5.8 `MetaHumanCharacter` Python script execution (`UnrealEditor.exe` was not running).
- **Next ARC (`ARC 02`) Requirements:**
  1. Explicit authorization to start **ARC 02** in `d:\work\metahuman\`.
  2. Approval of the pure-Python `metahuman-mcp` (`stdio`) package layout and default allowlisted filesystem roots for `.dna` inspection.
  3. *(Optional for ARC 03, not required to start ARC 02)*: Install *MetaHuman Creator Core Data* via Epic Games Launcher (`UE_5.8` Options) if `MetaHumanCharacter` / `MetaHumanGenerator` live editor tools are desired later.
