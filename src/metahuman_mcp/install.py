"""Installer / Codex configuration manager for the MetaHuman MCP server.

Modifies ``~/.codex/config.toml`` minimally and safely:
  - Creates a timestamped backup before any change.
  - Preserves every existing MCP server entry exactly.
  - Adds (or updates) only the ``[mcp_servers.metahuman-mcp]`` stanza.
  - Supports ``--dry-run``, ``--apply``, and ``--uninstall``.
  - Never reads or logs authentication secrets.

Usage::

    python -m metahuman_mcp.install --dry-run
    python -m metahuman_mcp.install --apply
    python -m metahuman_mcp.install --uninstall
"""

from __future__ import annotations

import argparse
import datetime
from pathlib import Path
import re
import shutil
import sys
import tomllib

SERVER_KEY = "metahuman-mcp"


def _default_config_path() -> Path:
    return Path.home() / ".codex" / "config.toml"


def _default_server_exe() -> str:
    """Return best-guess command to launch the server in the current Python install."""
    return sys.executable


def _timestamp() -> str:
    return datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")


def _load_toml_text(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def _has_server_entry(text: str, key: str) -> bool:
    """Check whether a [mcp_servers.<key>] header exists (quoted or unquoted)."""
    # Match both [mcp_servers.key] and [mcp_servers."key"]
    pattern = re.compile(
        r'^\s*\[mcp_servers\.(?:"?' + re.escape(key) + r'"?)\s*\]',
        re.MULTILINE,
    )
    return bool(pattern.search(text))


_SECTION_HEADER_RE = re.compile(r"^\s*\[([^\[\]]+)\]\s*(?:#.*)?$")


def _is_target_section(header_body: str, key: str) -> bool:
    escaped = re.escape(key)
    return bool(
        re.match(rf'^mcp_servers\.(?:"{escaped}"|{escaped})(?:\.|$)', header_body.strip())
    )


def _remove_server_entry(text: str, key: str) -> str:
    """Remove [mcp_servers.<key>] stanza and subtables cleanly, preserving multiline values."""
    kept_lines: list[str] = []
    skipping = False
    for line in text.splitlines(keepends=True):
        m = _SECTION_HEADER_RE.match(line)
        if m:
            skipping = _is_target_section(m.group(1), key)
            if skipping:
                continue
        elif skipping:
            continue
        kept_lines.append(line)

    result = "".join(kept_lines)
    result = re.sub(r"\n{3,}", "\n\n", result)
    stripped = result.strip()
    return (stripped + "\n") if stripped else ""


def _build_stanza(py_exe: str, workspace: str) -> str:
    """Build the TOML stanza for the metahuman-mcp stdio server."""
    py_exe_toml = py_exe.replace("\\", "\\\\")
    workspace_toml = workspace.replace("\\", "\\\\")
    return (
        f'\n[mcp_servers."{SERVER_KEY}"]\n'
        f'command = "{py_exe_toml}"\n'
        f'args = ["-m", "metahuman_mcp"]\n'
        f'env = {{"PYTHONPATH" = "{workspace_toml}\\\\src"}}\n'
    )


def _backup(path: Path) -> Path:
    ts = _timestamp()
    backup_path = path.with_suffix(f".backup-{ts}.toml")
    shutil.copy2(str(path), str(backup_path))
    return backup_path


def run_install(
    *,
    config_path: Path,
    py_exe: str,
    workspace: str,
    dry_run: bool,
    uninstall: bool,
    force: bool = False,
) -> int:
    """Core install/uninstall logic. Returns 0 on success, non-zero on error."""
    text = _load_toml_text(config_path)
    already_present = _has_server_entry(text, SERVER_KEY)

    if uninstall:
        if not already_present:
            print(f"[install] '{SERVER_KEY}' entry not found in {config_path}; nothing to do.")
            return 0
        new_text = _remove_server_entry(text, SERVER_KEY)
        tomllib.loads(new_text)
        if dry_run:
            print(f"[install] DRY RUN — would remove '{SERVER_KEY}' from {config_path}")
            return 0
        backup = _backup(config_path)
        print(f"[install] Backup created: {backup}")
        config_path.write_text(new_text, encoding="utf-8")
        print(f"[install] Removed '{SERVER_KEY}' from {config_path}")
        return 0

    # Install / update
    if already_present and not force:
        print(f"[install] '{SERVER_KEY}' already present in {config_path}. Use --force to overwrite.")
        return 0

    stanza = _build_stanza(py_exe, workspace)

    if already_present:
        cleaned = _remove_server_entry(text, SERVER_KEY)
        new_text = (cleaned.rstrip("\n") + "\n" + stanza) if cleaned else stanza.lstrip("\n")
    else:
        new_text = text.rstrip("\n") + "\n" + stanza
    tomllib.loads(new_text)

    if dry_run:
        print(f"[install] DRY RUN — would write to {config_path}")
        print("--- stanza to add ---")
        print(stanza)
        return 0

    # Backup first (only if file already exists)
    if config_path.exists():
        backup = _backup(config_path)
        print(f"[install] Backup created: {backup}")
    else:
        config_path.parent.mkdir(parents=True, exist_ok=True)

    config_path.write_text(new_text, encoding="utf-8")
    print(f"[install] '{SERVER_KEY}' registered in {config_path}")
    return 0


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(
        prog="metahuman-install",
        description="Register metahuman-mcp as a Codex MCP server in ~/.codex/config.toml",
    )
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--dry-run", action="store_true", help="Show changes without writing.")
    group.add_argument("--apply", action="store_true", help="Apply changes (creates timestamped backup).")
    group.add_argument("--uninstall", action="store_true", help="Remove metahuman-mcp entry.")
    p.add_argument("--force", action="store_true", help="Overwrite existing entry.")
    p.add_argument("--config", default=None, help="Path to config.toml (default: ~/.codex/config.toml).")
    p.add_argument("--python", default=None, help="Python executable path (default: sys.executable).")
    p.add_argument("--workspace", default=None, help="Workspace root (default: this package's parent).")
    args = p.parse_args(argv)

    config_path = Path(args.config) if args.config else _default_config_path()
    py_exe = args.python or _default_server_exe()
    workspace = args.workspace or str(Path(__file__).parent.parent.parent.parent)

    rc = run_install(
        config_path=config_path,
        py_exe=py_exe,
        workspace=workspace,
        dry_run=args.dry_run,
        uninstall=args.uninstall,
        force=args.force,
    )
    sys.exit(rc)


if __name__ == "__main__":
    main()
