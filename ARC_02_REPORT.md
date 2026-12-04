# ARC 02 Report — Read-Only Local MCP & Native DNA Inspector

**Date:** 2026-11-29
**Workspace:** `D:\work\metahuman`
**Repository:** https://github.com/abhishekbruno/metahuman.git
**Baseline commit:** `1ae4d9d0e37ff8e5aa24ef4a4c5cf8c85d3ae5ff`
**Verdict:** ✅ **PASS**

---

## 1. Environment Verified (Observed Evidence)

| Item | Evidence |
|---|---|
| Python | `3.12.10` (`%USERPROFILE%\AppData\Local\Programs\Python\Python312\python.exe`) |
| Unreal Engine | `5.8.4` (`D:\UE_5.8`, CL `58902052`) |
| Codex CLI | `0.171.0` (`%APPDATA%\npm\codex.cmd`) |
| Maya | NOT installed |
| MetaHuman Creator Core Data | NOT installed (Optional content absent) |
| UE Bridge (127.0.0.1:8000) | Offline during ARC 02 (UnrealEditor.exe not running) |
| Archetype DNA dir | `D:\UE_5.8\Engine\Plugins\MetaHuman\MetaHumanCoreTechLib\Content\ArchetypeDNA` — 3 files |

---

## 2. Deliverables Completed

### Phase 01 — Foundation

| File | Purpose |
|---|---|
| `src/metahuman_mcp/__init__.py` | Package init, `SERVER_NAME`, `SUPPORTED_PROTOCOL_VERSIONS` |
| `src/metahuman_mcp/config.py` | `RuntimeConfig`, `load_config()`, resource bounds constants |
| `src/metahuman_mcp/security.py` | Path containment, UNC/ADS/traversal/symlink guards, URL validation |
| `src/metahuman_mcp/__main__.py` | CLI entry point (`python -m metahuman_mcp`) |
| `src/metahuman_mcp/server.py` | Stdio JSON-RPC 2.0 MCP server loop |
| `pyproject.toml` | Dependency-free Python 3.12+ package metadata |
| `README.md` | Installation, usage, security, and compatibility guide |

### Phase 02 — Native DNA Inspector

| File | Purpose |
|---|---|
| `src/metahuman_mcp/dna_inspector.py` | Bounded pure-Python binary parser for DNA v2.1 (SectionLookupTable) and v2.2–v2.8 (IndexTable); descriptor, definition, and hierarchy validation |

### Phase 03 — MCP Tools

| Tool | Status |
|---|---|
| `metahuman_status` | ✅ Implemented and verified |
| `metahuman_detect_capabilities` | ✅ Implemented and verified |
| `metahuman_list_assets` | ✅ Implemented and verified |
| `metahuman_inspect_dna` | ✅ Implemented and verified |
| `metahuman_validate_dna` | ✅ Implemented and verified |

### Phase 04 — Security

Implemented in `security.py` and enforced at all entry points:
- Canonical `realpath`-based path containment
- `..` traversal rejection (raw string split check)
- UNC (`\\server\share`) and device path rejection
- NTFS Alternate Data Stream colon rejection
- Symlink/junction escape detection via `lstat()` + `realpath` comparison
- Bounded parsing: 256 MB file cap, 8 MB section cap, 128 IndexTable entries max, 1024 metadata entries max, 250,000 vector elements max, 65,536 string bytes max
- Auth & secret boundary: no authentication files or tokens are probed, stat'd, read, logged, or transmitted (auth probing removed in ARC 02.1)

### Phase 05 — Codex Integration

```
Backup created: %USERPROFILE%\.codex\config.backup-20261129T105201Z.toml
Registered:     %USERPROFILE%\.codex\config.toml — line 183
```

Stanza added:
```toml
[mcp_servers."metahuman-mcp"]
command = "C:\\...\\python.exe"
args = ["-m", "metahuman_mcp"]
env = {"PYTHONPATH" = "D:\\work\\metahuman\\src"}
```

Existing servers preserved: `unreal-mcp`, `wolfbook`, `node_repl`.

### Phase 06 — Testing & Release

| Test File | ARC 02 Methods | Result |
|---|---|---|
| `tests/test_security.py` | 27 | ✅ PASS |
| `tests/test_dna_inspector.py` | 31 (incl. 6 UE 5.8.4 archetype DNA) | ✅ PASS |
| `tests/test_mcp_server.py` | 17 | ✅ PASS |
| `tests/test_installer.py` | 9 | ✅ PASS |
| **Total (ARC 02)** | **84 tests in 3.68s** | **✅ OK** |

*(Note: Table reconciled in ARC 02.1 — an earlier draft miscounted the per-file breakdown as 21/29/20/8. Additional hardening regression tests added in ARC 02.1 are documented in `ARC_02_1_REPORT.md`.)*

Fixtures file: `tests/dna_fixtures.py` — synthetic only, no proprietary DNA committed.

---

## 3. Live Execution Evidence

### MCP Handshake (stdio)

```
→ initialize {"protocolVersion": "2025-03-26", "clientInfo": {"name":"test"}}
← {"result": {"protocolVersion": "2025-03-26", "serverInfo": {"name": "metahuman-mcp", "version": "0.2.0"}}}

→ tools/list
← 5 tools: metahuman_status, metahuman_detect_capabilities, metahuman_list_assets, metahuman_inspect_dna, metahuman_validate_dna
   All readOnlyHint:true, destructiveHint:false

→ tools/call metahuman_status {include_bridge_probe: false}
← {status:"ok", read_only_enforced:true, native_dna_inspector_ready:true, python:"3.12.10"}
```

### DNA Inspection — UE 5.8.4 Archetype Files

| File | Version | Joint Count | Mesh Count | Validation |
|---|---|---|---|---|
| `SKM_Face.dna` | 2.5 | >0 (observed) | >0 (observed) | PASS |
| `SKM_Body.dna` | 2.5 | >0 (observed) | >0 (observed) | PASS |
| `body_head_combined.dna` | 2.5 | >0 (observed) | >0 (observed) | PASS |

All 3 archetype files verified read-only (file sizes unchanged after inspection).

### Doctor Output

```
=== MetaHuman MCP Doctor ===

[1] Python version
  [PASS] Python >= 3.12  (found 3.12.10)
[2] Package imports
  [PASS] all 8 modules import cleanly
[3] Configuration
  [PASS] config loads  (2 allowed roots)
  [PASS] root exists: D:\work\metahuman
  [PASS] root exists: D:\UE_5.8\...\ArchetypeDNA
[4] DNA asset discovery
  [PASS] 3 .dna files in ArchetypeDNA
[5] Codex registration
  [PASS] 'metahuman-mcp' registered in config.toml
[6] Live stdio MCP test
  [PASS] initialize response
  [PASS] tools/list response
  [PASS] all 5 tools present
  [PASS] metahuman_status response
  [PASS] status.read_only_enforced

=== Result: PASS ===
```

---

## 4. Preservation Checks

| Invariant | Evidence |
|---|---|
| `D:\work\unreal-codex-mcp-integration` untouched | `git status --short` empty; no files modified |
| Existing Codex servers preserved | `unreal-mcp`, `wolfbook`, `node_repl` confirmed in config.toml after install |
| UE archetype DNA files unmodified | File sizes identical before/after test run |
| No proprietary DNA files committed | No `.dna` files in git working tree |
| No auth files accessed | Never probes, stats, reads, or transmits auth files |
| No external network calls | Only loopback `127.0.0.1:8000` (offline probe) |

---

## 5. Blockers & Explicit Limitations

| Item | Status |
|---|---|
| Unreal bridge live queries | BLOCKED — UnrealEditor.exe offline during ARC 02 |
| MetaHuman Generator toolset | BLOCKED — Optional Core Data not installed |
| Maya / DNACalib runtime | BLOCKED — Maya not installed |
| DNA v2.1 real-file testing | Only synthetic fixtures; no production v2.1 binaries available |
| DNA v2.6–v2.8 real-file testing | Parser derived from UE 5.8.4 SDK headers; no v2.6/v2.7/v2.8 real files available |
| RigLogic semantic evaluation | Out of scope; explicitly noted in all validation responses |

---

## 6. Security & Licensing

- MIT License applied to original source code only (`LICENSE`)
- Zero proprietary Epic binaries or DNA files committed
- Zero API keys, external hosting, or credential access
- Personal paths sanitized in this report (`%USERPROFILE%`)

---

## 7. ARC 03 Prerequisites

ARC 03 may begin when:
1. UnrealEditor.exe with the Unreal-Codex MCP bridge is running (`http://127.0.0.1:8000/mcp` online)
2. MetaHuman Optional Core Data is installed (enabling `MetaHumanGenerator` toolset)
3. Live `tools/call` to `list_toolsets` via the bridge returns `MetaHumanToolset`
4. ARC 02 commit verified merged to `origin/main`
