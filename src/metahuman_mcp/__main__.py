"""Entry point: ``python -m metahuman_mcp`` or the ``metahuman-mcp`` console script."""

from __future__ import annotations

import argparse
import sys

from .config import load_config
from .server import run


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="metahuman-mcp",
        description="Read-only MetaHuman inspection stdio MCP server.",
    )
    p.add_argument(
        "--extra-root",
        dest="extra_roots",
        action="append",
        default=[],
        metavar="DIR",
        help="Additional read-only root directory (may be repeated). Requires explicit opt-in.",
    )
    p.add_argument(
        "--unreal-endpoint",
        default=None,
        metavar="URL",
        help="Override Unreal MCP bridge endpoint (default: http://127.0.0.1:8000/mcp).",
    )
    p.add_argument(
        "--legacy-calib-dir",
        default=None,
        metavar="DIR",
        help="Path to MetaHuman DNA Calibration library checkout (optional).",
    )
    p.add_argument(
        "--config",
        default=None,
        metavar="FILE",
        help="Path to optional TOML configuration file.",
    )
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    try:
        config = load_config(
            config_file=args.config,
            extra_roots=args.extra_roots,
            unreal_endpoint=args.unreal_endpoint,
            legacy_calib_dir=args.legacy_calib_dir,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[metahuman-mcp] FATAL: Failed to load configuration: {exc}", file=sys.stderr)
        sys.exit(1)

    run(config)


if __name__ == "__main__":
    main()
