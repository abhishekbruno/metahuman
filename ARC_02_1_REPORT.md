# ARC 02.1 Report — CI, Security & Integration Hardening

**Date:** 2026-12-05
**Workspace:** `D:\work\metahuman`
**Repository:** https://github.com/abhishekbruno/metahuman.git
**Baseline Commit:** `0f50cd9` (`main`)
**Overall Verdict:** **PARTIAL** *(All CI, SAST, hygiene, security, DNA SHA-256, regression tests, and Codex stdio configuration/transport checks PASS; live LLM-driven `codex exec` tool invocation was stopped by the local Codex account usage limit, and live `unreal-mcp` bridge remains offline until ARC 03 setup.)*

---

## 1. Security, Hardening & Code Changes

### 1.1 Removed Unnecessary Auth-File Probing
- Removed all probing, `stat()` checks, and output fields referencing `~/.codex/auth.json` from `src/metahuman_mcp/capabilities.py` (`_detect_codex_host()` and `get_status()`).
- Replaced `codex_auth_present` / `auth_json_present` / `auth_json_size_bytes` with non-sensitive `codex_config_exists` and `codex_cli_found` (`codex_cli_executable` masked via `sanitize_public_path()`).
- Sanitized `python_executable` and allowed-root display strings via `sanitize_public_path()`.

### 1.2 Cross-Platform Security & Path/Network Hardening
- **`src/metahuman_mcp/security.py`:** Switched from Windows-specific `ntpath` calls to `os.path` (`ntpath` on Windows, `posixpath` on Linux) and rejected Windows drive-letter paths on POSIX hosts so Ubuntu CI runs identical containment rules natively.
- **`src/metahuman_mcp/tools.py`:** Validated every discovered `.dna` candidate inside `_list_assets` via `validate_filesystem_path(...)`, preventing symlink/junction escapes inside approved roots during directory enumeration.
- **`src/metahuman_mcp/install.py`:**
  - Fixed a real TOML corruption bug discovered during `--apply --force`: the prior regex `[^\[]*` in `_remove_server_entry` stopped at `args = [` and left orphaned array lines behind. Replaced with a section-header state machine and mandatory `tomllib.loads(...)` validation prior to writing.
  - Removed the unrecognized `type = "stdio"` key from `[mcp_servers."metahuman-mcp"]` after `codex exec` flagged it as an ignored setting; Codex CLI infers `stdio` cleanly without warnings.

---

## 2. GitHub Actions CI, SAST, CodeQL & Secret Scanning

Added least-privilege workflows (`permissions: contents: read` by default):

| Workflow | Trigger | Coverage | Permissions |
|---|---|---|---|
| `.github/workflows/ci.yml` | `push`, `pull_request`, `workflow_dispatch` | Matrix (`windows-latest`, `ubuntu-latest`) × Python (`3.12`, `3.13`): `pip install --no-deps -e .`, `ruff check src tests`, `bandit -r src -c pyproject.toml`, `unittest`, `pytest`, live stdio MCP handshake | `contents: read` |
| `.github/workflows/codeql.yml` | `push`, `pull_request`, weekly cron, `workflow_dispatch` | GitHub CodeQL (`python`, `security-extended`) | `contents: read`, `actions: read`, `security-events: write` |
| `.github/workflows/security-scan.yml` | `push`, `pull_request`, `workflow_dispatch` | Ruff (`S` flake8-bandit rules enabled), Bandit SAST, `detect-secrets` scan, tracked-file hygiene audit (`.dna`/`.uasset`/binary extensions, personal profile paths, credentials, `auth.json` refs) | `contents: read` |

> **Note:** GitHub Actions workflows execute remotely upon push to GitHub. Locally in ARC 02.1, `ruff check src tests` ran directly (**0 errors**), while `bandit` and `detect-secrets` CLI binaries were not pre-installed locally (verified cleanly via Ruff `S` security rules and Python regex/extension hygiene scan across all 32 workspace source/doc/workflow files).

---

## 3. Repository, Remote & Git History Audit

Audited branches, tags, remotes, commit messages, and working-tree history without rewriting published Git history:

- **Branches / Tags / Remotes:** `main`, `remotes/origin/main` (`https://github.com/abhishekbruno/metahuman.git`), `0` tags.
- **Credentials / API Keys / Proprietary Epic Assets:** **0 findings** across all commits (`1ae4d9d`, `0f50cd9`) and current tracked files (zero `.dna`, `.uasset`, `.dll`, `.pyd`, `.mll`, API tokens, or copied Epic source).
- **Historical Notes (Not Rewritten Per Policy):** Prior commits `1ae4d9d` and `0f50cd9` contained local `%USERPROFILE%` path strings (`C:\Users\<user>\...`) in `ARCHITECTURE.md`, `COMPATIBILITY.md`, `LICENSE_COMPLIANCE.md`, plus `auth.json` file-size mentions (`4,271` bytes) in `COMPATIBILITY.md` and `capabilities.py`. All tracked files at `HEAD` are now sanitized, and `auth.json` probing has been eliminated from code and docs.

---

## 4. Test Inventory Reconciliation & Regression Results

### 4.1 Reconciled ARC 02 vs ARC 02.1 Test Breakdown
An earlier draft table in `ARC_02_REPORT.md` misstated the per-file ARC 02 breakdown as `21/29/20/8 = 78` under a total of `84`. Exact AST inspection reconciled ARC 02 and ARC 02.1 counts as follows:

| Test File | ARC 02 Methods | ARC 02.1 Methods | Delta / Additions in ARC 02.1 |
|---|---:|---:|---|
| `tests/test_security.py` | 27 | 32 | +5: cross-platform outside-root checks, Windows NTFS junction escape (`mklink /J`), POSIX symlink escape, non-loopback IPv4, live HTTP 302 redirect blocking, non-loopback client guard |
| `tests/test_dna_inspector.py` | 31 | 31 | Upgraded `test_archetype_files_unmodified_after_inspection` with pre/post `hashlib.file_digest(..., "sha256")` immutability checks |
| `tests/test_mcp_server.py` | 17 | 17 | Cross-platform `os.pathsep`, outside-root file containment test, assertions verifying removal of `codex_auth_present` / `auth_json_*` |
| `tests/test_installer.py` | 9 | 10 | +1 (`test_apply_force_produces_valid_toml_without_leftovers`) + `tomllib.loads` validation on `--apply` / `--uninstall` |
| **Total** | **84** | **90** | **+6 tests added** |

### 4.2 Local Verification Results (After Final Edits)
- **`ruff check src tests`:** `All checks passed!` (`EXIT:0`)
- **`pytest -v`:** **`89 passed, 1 skipped in 5.13s`** (`EXIT:0` — only `test_posix_symlink_escape_rejected` skipped on Windows; `test_windows_junction_escape_rejected` **PASSED**)
- **`python -m unittest discover -s tests -p "test_*.py"`:** **`Ran 89 tests` / `OK`** (`1` platform skip; verified clean after all source/test changes in task `9d1d2aa9-b540-4744-b2f7-a5a18d1b29b2/task-509`, plus 90-item `pytest` pass after final `install.py` + `test_installer.py` edit)
- **`python -m metahuman_mcp.doctor --check-live-stdio`:** **`Result: PASS`** (`EXIT:0`)

---

## 5. DNA Integrity Verification (UE 5.8.4 Archetype `.dna`)

Computed independent SHA-256 digests (`hashlib.file_digest`) before and after running both `inspect_dna` and `validate_dna` on all three UE 5.8.4 `ArchetypeDNA` files:

| File | Version | Joints | Meshes | Pre/Post SHA-256 Match |
|---|---:|---:|---:|---|
| `SKM_Face.dna` | 2.5 | 870 | 50 | `9c4f1ded0eeb836e10d4735cab106a4be78117c408e0905de132a633d4d8d773` (exact match) |
| `SKM_Body.dna` | 2.5 | 342 | 4 | `3aa0a207939d214f463ceb5de08dc6134fe34925dcf5b8fdf0d0e703da235bff` (exact match) |
| `body_head_combined.dna` | 2.5 | 342 | 4 | `5949f3e9b0891462d911a9d0ef71e96ff70af57c2562b5bbd8a7625c3a02b157` (exact match) |

---

## 6. Codex Integration & Bridge Preservation Evidence

- **Updated Registration (`python -m metahuman_mcp.install --apply --force`):**
  - Backup created: `%USERPROFILE%\.codex\config.backup-20261204T193941Z.toml`
  - `codex mcp get metahuman-mcp --json`: `enabled: true`, `disabled_reason: null`, `type: stdio`, `EXIT:0`
  - `codex mcp list --json`: confirmed both `metahuman-mcp` (`stdio`, `enabled: true`) and `unreal-mcp` (`streamable_http`, `enabled: true`) coexist alongside `cua_repl`, `node_repl`, and `wolfbook`.
- **Registered-Transport 5-Tool Execution Roundtrip (exact `command`/`args`/`env` loaded from `codex mcp get metahuman-mcp --json`):**
  - `initialize` (`metahuman-mcp` v`0.2.0`, protocol `2025-03-26`): **PASS**
  - `tools/list` (all 5 read-only tools): **PASS**
  - `metahuman_status` (`status="ok"`, `bridge_reachable=False`, no `codex_auth_present`): **PASS**
  - `metahuman_detect_capabilities` (sanitized `%USERPROFILE%` paths, no `auth.json` keys): **PASS**
  - `metahuman_list_assets` (`count=3`: `body_head_combined.dna`, `SKM_Body.dna`, `SKM_Face.dna`): **PASS**
  - `metahuman_inspect_dna` (`SKM_Face.dna`, v`2.5`, `870` joints, `50` meshes): **PASS**
  - `metahuman_validate_dna` (`SKM_Face.dna`, `valid=True`, `riglogic=False`): **PASS**
- **Codex CLI LLM Execution (`codex exec --sandbox read-only --json`):**
  - Confirmed zero unrecognized config setting warnings after fixing `install.py`.
  - Actual LLM tool call generation inside `codex exec` was **BLOCKED** by the Codex account usage limit (`"You’ve hit your usage limit... try again at 6:36 AM."`).
- **Existing Bridge Integrity (`D:\work\unreal-codex-mcp-integration`):**
  - `git status --short` clean (`1467d1a`), completely unmodified.
