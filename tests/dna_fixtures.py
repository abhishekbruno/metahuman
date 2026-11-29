"""Shared synthetic DNA fixture builders for the metahuman-mcp test suite.

No proprietary Epic DNA files are committed. All synthetic fixtures mimic the
exact binary wire format observed from UE 5.8.4 / DNA SDK headers.
"""

from __future__ import annotations

import struct
from typing import Any

_U32 = struct.Struct(">I")
_U16 = struct.Struct(">H")
_U8 = struct.Struct(">B")

DNA_SIGNATURE = b"DNA"


def encode_u8(v: int) -> bytes:
    return _U8.pack(v)


def encode_u16(v: int) -> bytes:
    return _U16.pack(v)


def encode_u32(v: int) -> bytes:
    return _U32.pack(v)


def encode_i32(v: int) -> bytes:
    return struct.pack(">i", v)


def encode_str(s: str) -> bytes:
    enc = s.encode("utf-8")
    return encode_u32(len(enc)) + enc


def encode_vec_u16(vals: list[int]) -> bytes:
    return encode_u32(len(vals)) + struct.pack(f">{len(vals)}H", *vals) if vals else encode_u32(0)


def encode_vec_str(strs: list[str]) -> bytes:
    return encode_u32(len(strs)) + b"".join(encode_str(s) for s in strs)


def encode_lod_mapping(lods: list[int], rows: list[list[int]]) -> bytes:
    out = encode_vec_u16(lods)
    out += encode_u32(len(rows))
    for row in rows:
        out += encode_vec_u16(row)
    return out


def build_descriptor(
    name: str = "TestMH",
    archetype: int = 2,     # caucasian
    gender: int = 0,        # male
    age: int = 25,
    metadata: list[tuple[str, str]] | None = None,
    translation_unit: int = 0,
    rotation_unit: int = 0,
    coord: tuple[int, int, int] = (1, 2, 3),  # right, up, front
    lod_count: int = 4,
    max_lod: int = 0,
    complexity: str = "Simple",
    db_name: str = "TestDB",
) -> bytes:
    out = encode_str(name)
    out += encode_u16(archetype)
    out += encode_u16(gender)
    out += encode_u16(age)
    metas = metadata or []
    out += encode_u32(len(metas))
    for k, v in metas:
        out += encode_str(k) + encode_str(v)
    out += encode_u16(translation_unit)
    out += encode_u16(rotation_unit)
    out += encode_u16(coord[0]) + encode_u16(coord[1]) + encode_u16(coord[2])
    out += encode_u16(lod_count)
    out += encode_u16(max_lod)
    out += encode_str(complexity)
    out += encode_str(db_name)
    return out


def build_definition(
    gui_controls: list[str] | None = None,
    raw_controls: list[str] | None = None,
    joints: list[str] | None = None,
    blend_shapes: list[str] | None = None,
    animated_maps: list[str] | None = None,
    meshes: list[str] | None = None,
    mesh_bs_from: list[int] | None = None,
    mesh_bs_to: list[int] | None = None,
    joint_hierarchy: list[int] | None = None,
    extra_tail: bytes = b"",
) -> bytes:
    joints = joints or ["root", "jaw", "l_eye", "r_eye"]
    meshes = meshes or ["face_mesh", "body_mesh"]
    blend_shapes = blend_shapes or ["browUp", "mouthOpen"]
    joint_hierarchy = joint_hierarchy if joint_hierarchy is not None else [0, 0, 0, 0]

    out = b""
    # 4 LOD mappings (all minimal but valid)
    for i in range(4):
        # lod 0 -> row 0, lod 1 -> row 1 (if joints > 1)
        lod_count_map = min(len(joints), 2)
        lods_arr = list(range(lod_count_map))
        rows = [[j for j in range(len(joints))]] * lod_count_map
        out += encode_lod_mapping(lods_arr, rows)

    out += encode_vec_str(gui_controls or ["Ctrl_L_brow", "Ctrl_jaw"])
    out += encode_vec_str(raw_controls or ["CTRL_L_brow", "CTRL_jaw"])
    out += encode_vec_str(joints)
    out += encode_vec_str(blend_shapes)
    out += encode_vec_str(animated_maps or ["AnimMap_blink"])
    out += encode_vec_str(meshes)
    out += encode_vec_u16(mesh_bs_from or [0])
    out += encode_vec_u16(mesh_bs_to or [0])
    out += encode_vec_u16(joint_hierarchy)
    out += extra_tail
    return out


# ---------------------------------------------------------------------------
# Full file builders
# ---------------------------------------------------------------------------

def build_legacy_v21(desc_bytes: bytes, defn_bytes: bytes) -> bytes:
    """Build a minimal valid legacy DNA v2.1 binary blob."""
    header = DNA_SIGNATURE + struct.pack(">HH", 2, 1)
    # SectionLookupTable: 8 offsets
    # Data starts at offset 7 (header) + 32 (table) = 39
    data_start = 7 + 32
    desc_off = data_start
    defn_off = desc_off + len(desc_bytes)
    # Remaining sections at 0 (absent)
    table = struct.pack(">8I", desc_off, defn_off, 0, 0, 0, 0, 0, 0)
    body = desc_bytes + defn_bytes
    return header + table + body + b"AND"


def build_index_entry(layer_id: str, offset: int, data: bytes, ver_maj: int = 1, ver_min: int = 0) -> bytes:
    """Build a single 16-byte IndexEntry."""
    id_bytes = layer_id.encode("ascii")[:4].ljust(4, b"\x00")
    return struct.pack(">4sHHII", id_bytes, ver_maj, ver_min, offset, len(data))


def build_modern(version: int, layers: list[tuple[str, bytes]], ver_map: dict[str, tuple[int, int]] | None = None) -> bytes:
    """Build a minimal valid modern DNA (v2.2+) binary blob."""
    assert 2 <= version <= 8
    header = DNA_SIGNATURE + struct.pack(">HH", 2, version)

    # Header(7) + count(4) + entries(16*n)
    n_entries = len(layers)
    table_header_size = 7 + 4 + 16 * n_entries

    # Compute offsets
    offsets: list[int] = []
    cur_off = table_header_size
    for _, data in layers:
        offsets.append(cur_off)
        cur_off += len(data)

    ver_map = ver_map or {}

    # Build index table
    idx_table = encode_u32(n_entries)
    for idx, (layer_id, data) in enumerate(layers):
        vmaj, vmin = ver_map.get(layer_id, (1, 0))
        idx_table += build_index_entry(layer_id, offsets[idx], data, vmaj, vmin)

    body = b"".join(data for _, data in layers)
    return header + idx_table + body


def minimal_valid_v25() -> bytes:
    """Minimal valid DNA v2.5 blob with desc + defn + placeholder layers."""
    # lod_count=2 matches the 2 LOD entries built by build_definition(joints=4 joints -> min(4,2)=2)
    desc = build_descriptor(lod_count=2)
    defn = build_definition()
    placeholder = b"\x00" * 4  # minimal non-empty placeholder
    layers: list[tuple[str, bytes]] = [
        ("desc", desc),
        ("defn", defn),
        ("bhvr", placeholder),
        ("geom", placeholder),
        ("mlbh", placeholder),
        ("rbfb", placeholder),
        ("rbfe", placeholder),
        ("jbmd", placeholder),
        ("twsw", placeholder),
    ]
    return build_modern(5, layers)


def minimal_valid_v21() -> bytes:
    desc = build_descriptor(lod_count=2)
    defn = build_definition()
    return build_legacy_v21(desc, defn)
