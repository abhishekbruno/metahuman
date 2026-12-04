# Security, Isolation & Integrity Policy (`ARC 01`)

This policy governs the MetaHuman MCP extension and extends [D:\work\unreal-codex-mcp-integration\docs\SECURITY.md](file:///D:/work/unreal-codex-mcp-integration/docs/SECURITY.md) without altering the existing bridge.

---

## 1. Threat Model & Trust Boundaries

1. **Local Single-User Workstation Boundary:**
   - `metahuman-mcp` runs exclusively as a local **stdio** child process launched by the authenticated Codex CLI (`0.171.0`) or Codex Desktop (`26.1120.6357.0`) client.
   - **No Network Exposure for `metahuman-mcp`:** It binds **zero** TCP/UDP ports.
   - **Codex Authentication Boundary:** `metahuman-mcp` inherits local user execution privileges from Codex when spawned over stdio. Authentication files or tokens must **never** be probed, stat'd, read, logged, cached, or forwarded. Zero API keys or external hosting are permitted.
2. **Loopback & Two-Factor Unreal Editor Guard:**
   - When calling `unreal-mcp`, the adapter must strictly reuse the existing invariants from `bridge_mcp.py`, `configure.py`, and `unreal_session.py`:
     - Only `http://127.0.0.1:<port>/mcp` or `http://localhost:<port>/mcp` without query, fragment, credentials, or HTTP redirects (`NoRedirect`).
     - `guard_listener_overrides` rejects `0.0.0.0`, `::`, `*`, `any`, or non-loopback `DefaultBindAddress` / `ListenerOverrides`.
     - Two-factor editor identity (`Win32_Process` CIM PID + unique `.uproject` CLI path + `LogsToolset.GetLogEntries` `Running engine for game:` / `Engine Version: 5.8.`) must pass before any Unreal asset inspection or write operation.
   - Untrusted `.uproject` directories or untrusted `.dna` files from external sources must only be inspected with `NativeDnaInspector` (bounded pure-Python header/index reader) before opening Unreal Editor.

---

## 2. Path Validation Policy (Windows x64)

All filesystem and Unreal Content paths supplied to MCP tools must pass strict canonical validation before any I/O:

1. **Filesystem Paths (`.dna`, export directories, external tool roots):**
   - Resolve via `os.path.realpath(os.path.abspath(path))` (resolving junctions and symlinks).
   - Reject Windows UNC paths (`\\server\share`), extended/device prefixes (`\\?\`, `\\.\`), NTFS Alternate Data Streams (`:` after drive letter), null bytes, and `..` traversal components.
   - Enforce **root containment** via `os.path.commonpath([allowed_root, resolved]) == allowed_root` (matching `programmatic.py::_FileOpener._is_under` cross-drive safety).
   - Default allowlisted filesystem roots: configured `.uproject` directory (excluding `Intermediate/` unless read-only stub), explicit user-configured MetaHuman workspace/export root, and `Engine/Plugins/MetaHuman/` (strictly **read-only** for archetype inspection).
   - Extension allowlists: `.dna` for DNA inspection/validation; `.json`/`.txt` for read-only reports. Reject executable extensions inside asset paths.
2. **Unreal Package Paths:**
   - Require canonical `/Game/...` long package paths (no `..`, no whitespace/control chars, no `/Engine/` writes).
   - Never invoke `AssetTools.save_assets([])` (blanket Save All) or mutate assets outside the explicit task-owned package allowlist (`EditorStateGuard`).

---

## 3. Binary `.dna` & Parser Safety Policy

- **Bounded Parsing:** Native Python inspection (`NativeDnaInspector`) must check file size before reading (`max_header_probe_bytes` for header/index inspection; hard configurable ceiling e.g. `256 MB` for full geometry inspection).
- **Index Table Bounds Verification:** Every `IndexTable` entry `(id, version, offset, size)` in DNA `v2.2+` (and every `SectionLookupTable` offset in `v2.1`) must satisfy:
  - `offset >= header_end`
  - `size >= 0`
  - `offset + size <= actual_file_size`
  - Reject overlapping or out-of-bounds offsets immediately before allocating buffers (mirroring UE 5.8 `DNA.h::UnknownLayer` `archive.boundSize` defense).
- **JSON Expansion Guard:** Converting a binary `.dna` to JSON expands size roughly **2.7x–3x** (`examples/dna_binary_to_json_demo.py` documents `Ada.dna` ~73 MB -> ~201 MB JSON). Full JSON dumps must be blocked by default in MCP responses (which have token/payload limits); MCP tools return compact summaries or write bounded files only under explicit ARC 04+ export paths.

---

## 4. Backup, Rollback & Rig Integrity Policies

### 4.1 Backup & Rollback (Required Before Any Mutation in ARC 03+)
- **Config & File Writes:** Reuse `configure.write_backed_up` semantics—create a `<filename>.backup-<UTC_TIMESTAMP>` sibling copy before modifying `.uproject`, `.ini`, `config.toml`, or `.dna` files; write via temp file + atomic `os.replace`.
- **Unreal Asset Edits:** Verify `AssetTools.can_edit_asset`, `IsPIERunning == False`, and `AssetTools.is_dirty` via `EditorStateGuard` before edits; duplicate target assets into an isolated staging path (e.g., `/Game/CodexMetaHumanTests/`) during automated validation; never overwrite existing production MetaHuman assets without explicit user confirmation and backup checkpoint.
- **Session Cleanup Guarantee:** Any `MetaHumanCharacterEditorSubsystem.TryAddObjectToEdit` open handle must be paired with `try/finally` calling `RemoveObjectToEdit` (`MetaHumanToolset.end_edit`), preventing leaked edit locks or unfreed texture-synthesis model memory.

### 4.2 Rig & DNA Integrity Invariants
Derived from `MetaHuman-DNA-Calibration/README.md`, `DNA.h`, and `MetaHumanCharacterEditorSubsystem.h`:
1. **Mandatory Neck & Facial Root Joints:** Never remove or rename `neck_01`, `neck_02`, or `FACIAL_C_FacialRoot` (required to stitch head DNA to body skeleton/rig). Body scenes also depend on `head`, `root`, and `spine_04`.
2. **Structural Consistency Checks (`metahuman_validate_dna`):**
   - Valid `DNA` magic header (`b"DNA"`), recognized `FileVersion` (`2.1` or `2.2–2.8`), `"AND"` EOF signature on `v2.1`, non-truncated `IndexTable` on `v2.2+`.
   - When geometry/definition layers are inspected: `jointParentIndex[i] < jointCount` (no cycles/out-of-bounds), `skinWeights.len == vertexCount`, normalized influence counts `<= maximumInfluencePerVertex`, valid `blendShapeChannelIndex`, and LOD monotonic monotonicity (`LOD0 >= LOD1 >= ...`).
3. **Format Downgrade Block:** Never feed a `FileVersion >= 2.2` DNA file (such as UE 5.8 `v2.5`) into legacy `DNACalib 6.8.0` (`v2.1`-only), and never silently strip `mlbh`/`rbfb`/`rbfe`/`jbmd`/`twsw`/`mlbe`/`dsce` layers when migrating modern characters.

---

## 5. Subprocess Isolation & Resource Management

### 5.1 Subprocess Isolation (Legacy Python / Maya / Headless UE)
- **Strict Process Separation:** Host `metahuman-mcp` (`Python 3.12.10`) never loads incompatible ABIs (`_py3dna.pyd` for Python `3.7/3.9/3.10`, `UnrealEditor` Python `3.11.8`, or Maya libraries).
- **Safe Invocation:** Always invoke worker subprocesses with argument arrays (`shell=False`), sanitized `env` (explicit allowlist: `SYSTEMROOT`, `TEMP`, `TMP`, `PATH` scoped to the worker runtime/DLL directory only), and explicit `cwd`.
- **Windows DLL Guard:** Legacy workers must use Python `os.add_dll_directory()` pointing strictly to the verified local `lib/Maya202x/windows` folder rather than polluting global Windows `PATH`.
- **Timeouts & Process-Tree Cleanup:** Enforce strict wall-clock timeouts per worker class (e.g., `15s` DNA inspection, `60s` calibration, `120s` headless `UnrealEditor-Cmd.exe`) and attach Windows Job Objects (`KILL_ON_JOB_CLOSE`) or `taskkill /PID <pid> /T /F` on timeout so orphaned `mayapy`/`UnrealEditor-Cmd` processes never accumulate.

### 5.2 Resource Management Policy (Windows x64)
- Aligns with [resource-management.md](file:///D:/work/unreal-codex-mcp-integration/skills/unreal-mcp/references/resource-management.md):
  - Check available system RAM and disk space before launching `UnrealEditor.exe` or `UnrealEditor-Cmd.exe` (MetaHuman editing loads large meshes, NNE models, and texture synthesis assets).
  - Serialize game-thread MCP tool invocations sequentially; never fire parallel `BuildMetaHuman`, `ConformToTargetMeshes`, or `ExportDCC` requests.
  - Cap cached/loaded `.dna` artifacts in `metahuman-mcp` memory; stream or slice headers/index tables (`< 4 KB`) for `metahuman_inspect_dna(mode="header"|"layers")` instead of reading entire 70+ MB `.dna` files into RAM.
