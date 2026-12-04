"""Path, URI, and privacy sanitization guards for Windows x64 and POSIX hosts."""

from __future__ import annotations

from collections.abc import Iterable
import os
from pathlib import Path
import re
import stat
from urllib.parse import urlsplit


class SecurityError(ValueError):
    """Raised when a path, URL, or resource violates security boundaries."""


_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:[\\/]")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
_UE_PACKAGE_RE = re.compile(
    r"^/(?:Game|Engine|[A-Za-z0-9_]+)(?:/[A-Za-z0-9_.-]+)*(?:\.[A-Za-z0-9_]+)?$"
)


def _is_reparse_point(path: Path) -> bool:
    """Detect symlinks or Windows directory junctions cleanly."""
    try:
        st = path.lstat()
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    file_attrs = getattr(st, "st_file_attributes", 0)
    # FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
    return bool(file_attrs & 0x0400)


def _reject_unsafe_raw_path(raw: str) -> None:
    if not isinstance(raw, str) or not raw.strip():
        raise SecurityError("Path must be a non-empty string")
    if _CONTROL_CHAR_RE.search(raw):
        raise SecurityError("Path contains invalid control characters or null bytes")
    if raw.startswith(("\\\\", "//")):
        raise SecurityError("UNC, device, and extended-prefix paths are rejected")
    has_win_drive = len(raw) >= 2 and raw[1] == ":" and raw[0].isalpha()
    if os.name != "nt" and has_win_drive:
        raise SecurityError("Windows drive-letter paths are rejected on POSIX hosts")
    # Check for NTFS Alternate Data Streams (e.g. file.dna:stream or C:\x:ads).
    colon_check = raw[2:] if has_win_drive else raw
    if ":" in colon_check:
        raise SecurityError("NTFS Alternate Data Streams or malformed colons are rejected")
    parts = re.split(r"[\\/]+", raw)
    if ".." in parts:
        raise SecurityError("Parent directory traversal ('..') is rejected")


def _check_no_escaping_reparse_points(
    candidate: Path, allowed_roots_real: tuple[str, ...]
) -> None:
    """Verify no intermediate symlink/junction redirects outside allowed roots."""
    chain: list[Path] = []
    cur = candidate
    while True:
        chain.append(cur)
        parent = cur.parent
        if parent == cur:
            break
        cur = parent
    for node in reversed(chain):
        if _is_reparse_point(node):
            real_node = os.path.normcase(os.path.realpath(node))
            if not _is_under_any(real_node, allowed_roots_real):
                raise SecurityError(f"Symlink/junction escape detected at {node}")


def _is_under_any(resolved_norm: str, roots_norm: tuple[str, ...]) -> bool:
    for root in roots_norm:
        try:
            if os.path.commonpath([root, resolved_norm]) == root:
                return True
        except ValueError:
            # Different drives on Windows raise ValueError.
            continue
    return False


def normalize_allowed_roots(
    roots: Iterable[str | Path], *, require_existing: bool = True
) -> tuple[Path, ...]:
    """Validate and canonicalize configured root directories."""
    normalized: list[Path] = []
    for raw in roots:
        raw_str = str(raw)
        _reject_unsafe_raw_path(raw_str)
        if os.name == "nt" and not _DRIVE_PREFIX_RE.match(os.path.abspath(raw_str)):
            raise SecurityError(f"Root must resolve to a local drive path: {raw_str}")
        real = Path(os.path.realpath(os.path.abspath(raw_str)))
        if require_existing and not real.is_dir():
            raise SecurityError(f"Allowed root directory does not exist: {real}")
        normalized.append(real)
    return tuple(normalized)


def validate_filesystem_path(
    raw_path: str | Path,
    allowed_roots: Iterable[Path],
    *,
    allowed_extensions: tuple[str, ...] | None = None,
    must_exist: bool = True,
    allow_dir: bool = False,
) -> Path:
    """Validate a filesystem path strictly against canonical allowed roots."""
    raw_str = str(raw_path)
    _reject_unsafe_raw_path(raw_str)

    roots_list = list(allowed_roots)
    if not roots_list:
        raise SecurityError("No approved filesystem roots are configured")
    roots_norm = tuple(os.path.normcase(os.path.realpath(r)) for r in roots_list)

    if os.path.isabs(raw_str):
        abs_candidate = Path(os.path.abspath(raw_str))
    else:
        # Anchor relative paths strictly to the first root (workspace root).
        abs_candidate = Path(os.path.abspath(os.path.join(str(roots_list[0]), raw_str)))

    _check_no_escaping_reparse_points(abs_candidate, roots_norm)
    resolved_str = os.path.realpath(abs_candidate)
    resolved_norm = os.path.normcase(resolved_str)
    if not _is_under_any(resolved_norm, roots_norm):
        raise SecurityError("Path resolves outside approved read-only roots")

    resolved = Path(resolved_str)
    if must_exist:
        if allow_dir:
            if not resolved.exists():
                raise FileNotFoundError(f"Path not found: {resolved}")
        else:
            if not resolved.is_file():
                raise FileNotFoundError(f"File not found: {resolved}")

    if allowed_extensions is not None and not resolved.is_dir():
        ext = resolved.suffix.lower()
        allowed_lower = tuple(e.lower() for e in allowed_extensions)
        if ext not in allowed_lower:
            raise SecurityError(f"Unsupported file extension '{ext}'; allowed: {allowed_lower}")

    return resolved


def validate_ue_package_path(pkg_path: str) -> str:
    """Validate an Unreal virtual content path (e.g. /Game/Characters/MetaHumans)."""
    if not isinstance(pkg_path, str) or not pkg_path:
        raise SecurityError("Unreal package path must be a non-empty string")
    if _CONTROL_CHAR_RE.search(pkg_path) or ".." in pkg_path.split("/"):
        raise SecurityError("Invalid Unreal package path")
    if not _UE_PACKAGE_RE.match(pkg_path):
        raise SecurityError(f"Malformed Unreal package path: {pkg_path}")
    return pkg_path


def validate_loopback_url(url: str) -> str:
    """Validate that an HTTP MCP endpoint strictly targets loopback without redirects/credentials."""
    if not isinstance(url, str) or not url.strip():
        raise SecurityError("Endpoint URL must be a non-empty string")
    parsed = urlsplit(url.strip())
    if parsed.scheme != "http" or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise SecurityError(
            "Only plain loopback HTTP MCP URLs without credentials/query/fragment are allowed"
        )
    host = parsed.hostname or ""
    is_loopback = host.lower() == "localhost"
    if not is_loopback:
        import ipaddress

        try:
            is_loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            is_loopback = False
    if (
        not is_loopback
        or not parsed.path
        or (parsed.port is not None and not 1 <= parsed.port <= 65535)
    ):
        raise SecurityError(
            "MCP endpoint must bind strictly to a loopback host with a valid port and path"
        )
    return url.strip()


def sanitize_public_path(path_str: str) -> str:
    """Mask user home prefixes for public-facing reports while keeping workspace/engine clarity."""
    if not path_str:
        return path_str
    home = os.path.expanduser("~")
    if not home:
        return path_str
    placeholder = "%USERPROFILE%" if os.name == "nt" else "$HOME"
    if os.name == "nt":
        home_norm = home.replace("/", "\\").rstrip("\\")
        value_norm = path_str.replace("/", "\\")
        if os.path.normcase(value_norm).startswith(os.path.normcase(home_norm)):
            suffix = value_norm[len(home_norm) :]
            if not suffix or suffix.startswith("\\"):
                return placeholder + suffix
    else:
        home_norm = home.rstrip("/")
        if path_str.startswith(home_norm):
            suffix = path_str[len(home_norm) :]
            if not suffix or suffix.startswith("/"):
                return placeholder + suffix
    return path_str
