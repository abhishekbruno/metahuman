# Compatibility & Dependency Matrix (`ARC 01`)

All findings below were directly observed on **2026-11-29** on the target Windows x64 workstation unless explicitly marked as external/reference repository documentation.

---

## 1. Detected Host Environment

| Component | Detected Value / Path | Status | Verification Evidence |
| :--- | :--- | :--- | :--- |
| **OS / Architecture** | Windows x64 (`AMD64` / `x86_64`) | **VERIFIED** | System environment & `platform.machine()` |
| **Unreal Engine 5.8** | **UE 5.8.4** (`Changelist 58902052`, `++UE5+Release-5.8`, `CompatibleChangelist 55116800`) at `D:\UE_5.8` | **VERIFIED** | `D:\UE_5.8\Engine\Build\Build.version`, Launcher manifest `UE_5.8`, `HKCU:\SOFTWARE\Epic Games\Unreal Engine\Builds` |
| **Unreal Engine 4.0 Registry** | Registry key `HKLM:\...\Unreal Engine\4.0 -> C:\Program Files\Epic Games\4.0\` | **STALE / ABSENT** | `Test-Path "C:\Program Files\Epic Games\4.0"` returned `False` |
| **Quixel Bridge** | `QuixelBridge_5.8` (`5.8.0-55116800`) mapped to `D:\UE_5.8` | **VERIFIED** | Epic Games Launcher `.item` manifest |
| **Codex CLI** | `codex-cli 0.171.0` (`C:\Users\zone\AppData\Roaming\npm\codex.cmd`) | **VERIFIED** | `cmd /c codex --version` (`codex.ps1` blocked by PowerShell ExecutionPolicy) |
| **Codex Desktop & Auth** | `OpenAI.Codex_26.1120.6357.0_x64__2p2nqsd0c76g0`; `~/.codex/auth.json` present (`4,271` bytes); Node.js `v24.21.0` | **VERIFIED** | `Get-Process`, `node --version`, `Test-Path ~/.codex/auth.json` |
| **Host Python** | **Python 3.12.10** (`C:\Users\zone\AppData\Local\Programs\Python\Python312\python.exe`) | **VERIFIED** | `python --version`, `py -0p` (no 3.7/3.9/3.10, no conda, no `uv`) |
| **UE 5.8 Embedded Python** | **Python 3.11.8** (`D:\UE_5.8\Engine\Binaries\ThirdParty\Python3\Win64\python.exe`) | **VERIFIED** | Direct execution `--version` |
| **Autodesk Maya** | None installed | **ABSENT** | No `C:\Program Files\Autodesk`, no Maya uninstall/registry entries |
| **C++ Build Toolchain** | VS Build Tools 2026 (`18.11.0`) at `C:\Program Files (x86)\Microsoft Visual Studio\18\BuildTools` | **PARTIAL** | Registry uninstall key present; `cmake`, `cl`, `msbuild`, `swig` absent from `PATH` |
| **Existing Unreal-Codex Bridge** | `D:\work\unreal-codex-mcp-integration` (225/225 unit tests passing); live `unreal-mcp` (`127.0.0.1:8000`) offline | **VERIFIED (Offline)** | `python -m unittest`, `codex mcp list --json`, `Get-NetTCPConnection` |
| **Test Unreal Projects** | `D:\work\newpproject\UnrealCodexTest\UnrealCodexTest.uproject` (+ `EnvironmentTest`, `projecttest1`) | **VERIFIED** | `.uproject` enables `AIAssistant`, `ModelContextProtocol`, `AllToolsets` (no MetaHuman plugins) |

---

## 2. Installed UE 5.8 MetaHuman & DNA Plugins

| Plugin | Version | Default Enabled | Status / Notes | Evidence Path |
| :--- | :---: | :---: | :--- | :--- |
| **`MetaHumanCharacter`** | `1.0.0` (Beta) | `false` | **BLOCKED FOR FULL RUNTIME**: Optional Creator Core Data missing (`Content/Optional` absent) | `D:\UE_5.8\Engine\Plugins\MetaHuman\MetaHumanCharacter\MetaHumanCharacter.uplugin` |
| **`MetaHumanGenerator`** (Toolset) | `1.0` (Experimental) | `false` | Excluded from `AllToolsets.uplugin`; skips registration if Optional Content missing | `D:\UE_5.8\Engine\Plugins\Experimental\Toolsets\MetaHumanGenerator\MetaHumanGenerator.uplugin` |
| **`MetaHumanSDK`** | `1.0` | `true` | Provides `MetaHumanSDKEditor`, `MetaHumanSDKRuntime`, `InterchangeDNA` | `D:\UE_5.8\Engine\Plugins\MetaHuman\MetaHumanSDK\MetaHumanSDK.uplugin` |
| **`MetaHumanCoreTech`** | Engine-bundled | Dep | Contains `Content/ArchetypeDNA/*.dna` (`SKM_Face.dna`, `SKM_Body.dna`, `body_head_combined.dna`) | `D:\UE_5.8\Engine\Plugins\MetaHuman\MetaHumanCoreTechLib\MetaHumanCoreTech.uplugin` |
| **`MetaHumanAnimator`** (`MetaHuman`) | `5.0.0` | Dep | Footage ingest, Identity, Performance, Depth, Speech2Face, Fitting | `D:\UE_5.8\Engine\Plugins\MetaHuman\MetaHumanAnimator\MetaHuman.uplugin` |
| **`MetaHumanCalibrationProcessing`** | Engine-bundled | — | Camera calibration batch & selector utilities | `D:\UE_5.8\Engine\Plugins\MetaHuman\MetaHumanCalibrationProcessing\` |
| **`MetaHumanCoreML`** / **`Crowd`** / **`LiveLink`** / **`AnimationTools`** | Engine-bundled | — | Present in `D:\UE_5.8\Engine\Plugins\MetaHuman\` | Plugin directories |
| **`RigLogic`** | `13.2.5` (`RL 13.2.9`, `DNA 10.1.6`) | Dep | Supports DNA FileVersion `2.1` through `2.8` | `D:\UE_5.8\Engine\Plugins\Animation\RigLogic\RigLogic.uplugin` |
| **`DNACalib`** | `6.16.3` | — | UE C++ `DNACalibLib` & `DNACalibModule`; no standalone Python `.pyd` | `D:\UE_5.8\Engine\Plugins\Animation\DNACalib\DNACalib.uplugin` |
| **`GeneSplicer`** | `10.1.3` | — | Facial mixing runtime/lib | `D:\UE_5.8\Engine\Plugins\Animation\GeneSplicer\GeneSplicer.uplugin` |
| **`PythonScriptPlugin`** | `1.0` (Beta) | `false` | Required in `.uproject` if executing Python inside UE 5.8 Editor | `D:\UE_5.8\Engine\Plugins\Experimental\PythonScriptPlugin\PythonScriptPlugin.uplugin` |

### Critical Blocker: Missing MetaHuman Creator Core Data
In `MetaHumanCharacterEditorModule.cpp` (`IsOptionalMetaHumanContentInstalled()`), UE 5.8 checks:
1. `D:\UE_5.8\Engine\Plugins\MetaHuman\MetaHumanCharacter\Content\Optional` exists (`False` on host).
2. `Optional/TextureSynthesis/**/*.ar` exists (`False`).
3. `Optional/BodyTextures/*.uasset` exists (`False`).

Additionally, the Epic Games Launcher `UE_5.8` manifest records `Selective: {}`. Until *MetaHuman Creator Core Data* is installed via Epic Games Launcher, skin texture synthesis, default body textures, wardrobe starter content, and `MetaHumanGenerator`'s `MetaHumanToolset` registration remain blocked.

---

## 3. DNA Format & Library Compatibility Matrix

| Dimension | `MetaHuman-DNA-Calibration` (v1.3.1, `8297ff1`) | UE 5.8.4 Engine (`RigLogicLib` / `DNACalibLib`) | Native Pure-Python Inspector (`ARC 02` Design) |
| :--- | :--- | :--- | :--- |
| **DNA Library Version** | `7.1.0` (`DNA_VERSION_STRING`) | `10.1.6` | Format-agnostic binary header/index parser |
| **DNACalib Version** | `6.8.0` | `6.16.3` | Read-only inspection & validation only |
| **RigLogic Version** | `embeddedRL4.mll` (legacy Maya) | `13.2.9` | N/A |
| **Supported `FileVersion`** | **`2.1` ONLY** (`Version version{2, 1}` exact match) | **`2.1` and `2.2`–`2.8`** (`latest = v28`) | **`2.1` and `2.2`–`2.8`** |
| **Binary Layout** | Fixed `SectionLookupTable` (8 offsets) + `"AND"` EOF | `2.1`: `SectionLookupTable`; `2.2+`: dynamic `IndexTable` | Parses both `SectionLookupTable` and `IndexTable` |
| **Supported Layers** | `desc`, `defn`, `bhvr`, `geom` | `desc`, `defn`, `bhvr`, `geom`, `mlbh`(2.3+), `rbfb`/`jbmd`/`twsw`(2.4+), `rbfe`(2.5+), `mlbe`(2.6+), `dsce`(2.7+) | Validates all layer tags, versions, and byte bounds |
| **UE 5.6+ / 5.8 Compatibility** | **INCOMPATIBLE** (explicitly noted in `README.md`; rejects `v2.2+`) | **NATIVE** (all 3 `ArchetypeDNA/*.dna` files verified as `v2.5` with 9 layers) | **COMPATIBLE** (inspects `v2.1` & `v2.5+` natively) |
| **UE <= 5.5 Compatibility** | **SUPPORTED** (`DHI` and `MH.4` legacy rigs) | **SUPPORTED** (via `v21` reader path) | **COMPATIBLE** |

### Observed UE 5.8.4 `ArchetypeDNA` Binary Signatures
Inspected directly in `D:\UE_5.8\Engine\Plugins\MetaHuman\MetaHumanCoreTechLib\Content\ArchetypeDNA\`:
- `body_head_combined.dna` (`6,722,748` bytes): magic `b'DNA'`, big-endian `FileVersion 2.5`, 9 layers (`desc 1.1`, `defn 1.1`, `bhvr 1.1`, `geom 1.1`, `mlbh 1.0`, `rbfb 1.0`, `rbfe 1.0`, `jbmd 1.0`, `twsw 1.0`), exact contiguous span ending at `6,722,748`.
- `SKM_Body.dna` (`4,192,480` bytes): magic `b'DNA'`, `FileVersion 2.5`, same 9 layers.
- `SKM_Face.dna` (`11,200,323` bytes): magic `b'DNA'`, `FileVersion 2.5`, same 9 layers.

---

## 4. Python & DCC Runtime Matrix

| Runtime / Binary | Python ABI / Host Req | Host Compatibility | Isolation Requirement |
| :--- | :--- | :--- | :--- |
| **Host `metahuman-mcp` Server** | Python **3.12.10** (stdlib) | **READY** | Must NOT import `_py3dna.pyd`, `_py3dnacalib.pyd`, or `unreal` |
| **UE 5.8 Embedded Python** | Python **3.11.8** (`UnrealEditor.exe` / `-Cmd`) | **READY (in-editor)** | Runs inside UE Editor process only (`MetaHumanCharacter` / `MetaHumanSDK`) |
| **`lib/Maya2022/windows`** (`_py3dna.pyd`, `_py3dnacalib.pyd`) | Python **3.7** | **INCOMPATIBLE** on host | Requires user-supplied Python 3.7 / Maya 2022 in isolated subprocess |
| **`lib/Maya2023/windows`** (`_py3dna.pyd`, `_py3dnacalib.pyd`) | Python **3.9** | **INCOMPATIBLE** on host | Requires user-supplied Python 3.9 / Maya 2023 in isolated subprocess |
| **`lib/Maya2024/windows`** (`_py3dna.pyd`, `_py3dnacalib.pyd`) | Python **3.10** (per `CHANGELOG.md` 1.3.0) | **INCOMPATIBLE** on host | Requires user-supplied Python 3.10 / Maya 2024 in isolated subprocess |
| **`dna_viewer`** (in `MetaHuman-DNA-Calibration`) | Maya 2022–2024 (`maya.cmds`, `maya.mel`, `OpenMaya`) | **UNAVAILABLE** (no Maya) | Out-of-process `mayapy` only (`dna_viewer.dnalib` requires `py3dna`) |
| **MetaHuman for Maya (Fab)** | Autodesk Maya + Epic Fab download (for UE 5.6+ DNA) | **UNAVAILABLE** (no Maya) | User-installed official Epic Fab distribution only |
