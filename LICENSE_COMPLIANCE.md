# License & Redistribution Compliance (`ARC 01`)

**Policy Core:** The MetaHuman MCP extension (`metahuman-mcp`) MUST remain clean-room original code (MIT-compatible with [D:\work\unreal-codex-mcp-integration\LICENSE](file:///D:/work/unreal-codex-mcp-integration/LICENSE)) and MUST NOT bundle, vendor, mirror, or redistribute proprietary Epic Games or Autodesk binaries, assets, or source code.

---

## 1. Third-Party License Inventory

| Component | Source / Location | Governing License | Redistribution Allowed? | Permitted Use & Constraints |
| :--- | :--- | :--- | :---: | :--- |
| **Unreal Codex Bridge** | `D:\work\unreal-codex-mcp-integration` | **MIT License** (Copyright Epic Games, Inc. & contributors) | Yes (MIT terms) | Retain MIT copyright/permission notice. Do not alter functioning bridge in ARC 01. |
| **MetaHuman DNA Calibration** | `https://github.com/woofyroblex/MetaHuman-DNA-Calibration.git` (commit `8297ff1`, fork of Epic repo) | **MetaHuman DNA Calibration License Agreement** (Proprietary) | **NO** | **Section 1:** Worldwide, nonexclusive, royalty-free, non-sublicensable Internal Production License only for developing/using tools enabling third-party software to export/edit MetaHuman Characters. *"You may not distribute the Software or make any use of the Software other than as expressly permitted in this Section 1."* **Section 2:** Exports governed by Epic Content EULA (UE / Twinmotion only). **Section 8:** Terminable by Epic for convenience (must delete copies/derivatives). |
| **Unreal Engine 5.8.4 & Bundled MetaHuman Plugins** | `D:\UE_5.8\Engine\Plugins\MetaHuman\*`, `RigLogic`, `DNACalib`, `GeneSplicer`, `MetaHumanGenerator` | **Unreal Engine EULA / Epic Content License Agreement** (Proprietary) | **NO** | Local execution against user's official Epic Games Launcher installation only. No copying of `.dll`, `.lib`, `.uplugin` C++/Python source, `.uasset`, or `ArchetypeDNA/*.dna` files. |
| **MetaHuman Creator Core Data** | Optional Epic Launcher component (`Content/Optional`) | **Epic Content License Agreement** | **NO** | User must opt-in and install via official Epic Games Launcher; currently **not installed** on this machine. |
| **MetaHuman for Maya (Fab)** | Epic Fab Marketplace | **Fab / Epic Content EULA** | **NO** | Recommended official path for UE 5.6+ Maya editing; user-installed only. |
| **Autodesk Maya (`mayapy`)** | External DCC (not installed) | **Autodesk Commercial / Education EULA** | **NO** | User-installed only; bridge invokes `mayapy` via user-configured path if present. |
| **Python 3.12.10 / UE Python 3.11.8** | Host & Engine Python | **PSF License** | N/A (System/UE) | Standard library (`stdlib`) preferred; no unapproved package installs. |

---

## 2. Mandatory Non-Redistribution Guardrails

1. **Zero Proprietary Files in Extension Repo (`d:\work\metahuman\` or future packages):**
   - **Prohibited:** `_py3dna.pyd`, `_py3dnacalib.pyd`, `dnacalib.dll`, `embeddedRL4.mll`, `MayaUERBFPlugin.mll`, `*.dna` (including `Ada.dna`, `Taro.dna`, `SKM_Face.dna`, `SKM_Body.dna`), `*.ma` / `*.mb`, `*.tga` / `*.dds`, `UnrealFest.zip`, Epic `*.cpp`/`*.h`/`*.py` copied from `D:\UE_5.8\Engine\Plugins\...` or `MetaHuman-DNA-Calibration`.
   - **Permitted:** Clean-room pure-Python implementations referencing documented binary layouts (`magic + FileVersion + SectionLookupTable/IndexTable`), JSON-RPC tool definitions, subprocess wrappers invoking user-installed tools at runtime, and documentation/architecture specs.
2. **User-Installed Official Dependency Resolution:**
   - UE 5.8.4 is discovered via Epic Games Launcher manifests / Windows registry (`HKCU:\SOFTWARE\Epic Games\Unreal Engine\Builds`) or explicit user flag.
   - Optional `MetaHuman-DNA-Calibration` (only for legacy `v2.1` rigs) is referenced solely by user-provided local directory path (`--legacy-calib-dir` or env/config pointer) — never auto-cloned, auto-downloaded, or vendored by the MCP server.
   - Missing optional dependencies (`MetaHuman Creator Core Data`, `Autodesk Maya`, `MetaHuman for Maya`, `MetaHuman-DNA-Calibration`) must surface explicit `BLOCKED` / `UNAVAILABLE` diagnostics with official installation instructions rather than silent workarounds.
3. **Repository Hygiene (`.gitignore` Enforcement for ARC 02+):**
   - Future implementation directories must ignore `*.dna`, `*.pyd`, `*.dll`, `*.mll`, `*.so`, `*.uasset`, `*.umap`, `*.ma`, `*.mb`, `*.zip`, `.venv/`, and `scratch/`.
4. **Clean-Room Scratch Cleanup Note:**
   - Temporary inspection artifacts downloaded during ARC 01 exist strictly outside `d:\work\metahuman\` in the session scratch directory (`C:\Users\zone\.gemini\antigravity\brain\9d1d2aa9-b540-4744-b2f7-a5a18d1b29b2\scratch\`) and are not part of deliverables.
