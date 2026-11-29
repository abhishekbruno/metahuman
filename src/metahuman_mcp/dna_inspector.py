"""Read-only pure-Python binary inspector and structural validator for MetaHuman DNA files.

Supports legacy DNA v2.1 (SectionLookupTable + trailing ``AND`` EOF marker)
and modern DNA v2.2-v2.8 (IndexTable with 4-character ASCII layer identifiers),
following the big-endian wire encoding observed in Epic Games RigLogic / DNA headers.

This module performs bounded structural, bounds, table, descriptor, and
definition integrity inspection. It deliberately avoids dumping complete DNA
geometry into MCP responses and clearly distinguishes structural verification
from full RigLogic runtime semantic validation.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import stat
import struct
from typing import Any

from .config import (
    MAX_DNA_FILE_BYTES,
    MAX_INDEX_ENTRIES,
    MAX_MESH_NAMES_RETURNED,
    MAX_METADATA_ENTRIES,
    MAX_SECTION_PARSE_BYTES,
    MAX_STRING_BYTES,
    MAX_VECTOR_ELEMENTS,
    RuntimeConfig,
)
from .security import SecurityError, validate_filesystem_path

DNA_SIGNATURE = b"DNA"
DNA_EOF_MARKER = b"AND"
SUPPORTED_GENERATION = 2
SUPPORTED_MIN_VERSION = 1
SUPPORTED_MAX_VERSION = 8

LEGACY_SECTION_ORDER = (
    "descriptor",
    "definition",
    "behavior",
    "controls",
    "joints",
    "blendShapeChannels",
    "animatedMaps",
    "geometry",
)

KNOWN_MODERN_LAYERS: dict[str, str] = {
    "desc": "Descriptor (identity, units, coordinate system, LOD summary)",
    "defn": "Definition (LOD mappings, control/joint/blendshape/mesh tables, hierarchy)",
    "bhvr": "Behavior (rig evaluation controls, PSD, joints, blendshapes, animated maps)",
    "geom": "Geometry (meshes, vertices, UVs, normals, blendshape deltas, skin weights)",
    "mlbh": "MachineLearningBehavior (v2.3+)",
    "rbfb": "RBFBehavior (v2.4+)",
    "jbmd": "JointBehaviorMetadata (v2.4+)",
    "twsw": "TwistSwingBehavior (v2.4+)",
    "rbfe": "RBFBehaviorExt (v2.5+)",
    "mlbe": "MachineLearningBehaviorExt (v2.6+)",
    "dsce": "DescriptorExt (v2.7+)",
}

ARCHETYPE_MAP: dict[int, str] = {
    0: "asian",
    1: "black",
    2: "caucasian",
    3: "hispanic",
    4: "alien",
    5: "other",
}

GENDER_MAP: dict[int, str] = {
    0: "male",
    1: "female",
    2: "other",
}

TRANSLATION_UNIT_MAP: dict[int, str] = {
    0: "cm",
    1: "m",
}

ROTATION_UNIT_MAP: dict[int, str] = {
    0: "degrees",
    1: "radians",
}

DIRECTION_MAP: dict[int, str] = {
    0: "left",
    1: "right",
    2: "up",
    3: "down",
    4: "front",
    5: "back",
}

ROTATION_SEQUENCE_MAP: dict[int, str] = {
    0: "xyz",
    1: "xzy",
    2: "yxz",
    3: "yzx",
    4: "zxy",
    5: "zyx",
}

FACE_WINDING_MAP: dict[int, str] = {
    0: "ccw",
    1: "cw",
}

_HEADER_STRUCT = struct.Struct(">3sHH")
_U32_STRUCT = struct.Struct(">I")
_LEGACY_TABLE_STRUCT = struct.Struct(">8I")
_INDEX_ENTRY_STRUCT = struct.Struct(">4sHHII")


class DnaParseError(ValueError):
    """Raised when a DNA file is malformed, truncated, corrupted, or unsupported."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class IndexEntry:
    layer_id: str
    version_major: int
    version_minor: int
    offset: int
    size: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.layer_id,
            "version": f"{self.version_major}.{self.version_minor}",
            "offset": self.offset,
            "size": self.size,
            "known": self.layer_id in KNOWN_MODERN_LAYERS,
        }


class _BoundedBinaryReader:
    """Big-endian cursor reader bounded to an explicit memoryview slice."""

    def __init__(
        self,
        data: bytes | bytearray | memoryview,
        *,
        max_string_bytes: int = MAX_STRING_BYTES,
        max_vector_elements: int = MAX_VECTOR_ELEMENTS,
    ) -> None:
        self._view = memoryview(data)
        self._pos = 0
        self._max_string_bytes = max_string_bytes
        self._max_vector_elements = max_vector_elements

    @property
    def pos(self) -> int:
        return self._pos

    @property
    def remaining(self) -> int:
        return len(self._view) - self._pos

    def read_bytes(self, n: int, label: str = "bytes") -> bytes:
        if n < 0:
            raise DnaParseError("negative_size", f"Negative read size for {label}: {n}")
        if self._pos + n > len(self._view):
            raise DnaParseError(
                "truncated_section",
                f"Unexpected end of section reading {label}: need {n} bytes at offset {self._pos}, have {self.remaining}",
            )
        out = bytes(self._view[self._pos : self._pos + n])
        self._pos += n
        return out

    def read_u8(self, label: str = "u8") -> int:
        return struct.unpack_from(">B", self.read_bytes(1, label))[0]

    def read_u16(self, label: str = "u16") -> int:
        return struct.unpack_from(">H", self.read_bytes(2, label))[0]

    def read_u32(self, label: str = "u32") -> int:
        return _U32_STRUCT.unpack_from(self.read_bytes(4, label))[0]

    def read_i32(self, label: str = "i32") -> int:
        return struct.unpack_from(">i", self.read_bytes(4, label))[0]

    def read_str(self, label: str = "string") -> str:
        length = self.read_u32(f"{label}.length")
        if length > self._max_string_bytes:
            raise DnaParseError(
                "string_limit_exceeded",
                f"String length {length} for {label} exceeds cap {self._max_string_bytes}",
            )
        if length == 0:
            return ""
        raw = self.read_bytes(length, f"{label}.data")
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise DnaParseError(
                "invalid_utf8",
                f"Invalid UTF-8 string in {label}: {exc}",
            ) from exc

    def _read_count(self, label: str) -> int:
        count = self.read_u32(f"{label}.count")
        if count > self._max_vector_elements:
            raise DnaParseError(
                "vector_limit_exceeded",
                f"Vector length {count} for {label} exceeds cap {self._max_vector_elements}",
            )
        return count

    def read_vec_u16(self, label: str = "vec<u16>") -> list[int]:
        count = self._read_count(label)
        if count == 0:
            return []
        raw = self.read_bytes(count * 2, f"{label}.elements")
        return list(struct.unpack(f">{count}H", raw))

    def read_vec_str(self, label: str = "vec<string>") -> list[str]:
        count = self._read_count(label)
        out: list[str] = []
        for idx in range(count):
            out.append(self.read_str(f"{label}[{idx}]"))
        return out

    def read_lod_mapping(self, label: str = "LODMapping") -> dict[str, Any]:
        lods = self.read_vec_u16(f"{label}.lods")
        row_count = self._read_count(f"{label}.indices")
        rows: list[list[int]] = []
        for idx in range(row_count):
            rows.append(self.read_vec_u16(f"{label}.indices[{idx}]"))
        return {"lods": lods, "rows": rows}


def _parse_descriptor(
    data: bytes,
    *,
    expect_exact_end: bool,
    max_metadata_entries: int,
) -> tuple[dict[str, Any], list[str], int]:
    warnings: list[str] = []
    reader = _BoundedBinaryReader(data)
    name = reader.read_str("desc.name")
    archetype_raw = reader.read_u16("desc.archetype")
    gender_raw = reader.read_u16("desc.gender")
    age = reader.read_u16("desc.age")

    meta_count = reader.read_u32("desc.metadata.count")
    if meta_count > max_metadata_entries:
        raise DnaParseError(
            "metadata_limit_exceeded",
            f"Metadata count {meta_count} exceeds configured cap {max_metadata_entries}",
        )
    metadata: list[dict[str, str]] = []
    for idx in range(meta_count):
        key = reader.read_str(f"desc.metadata[{idx}].key")
        value = reader.read_str(f"desc.metadata[{idx}].value")
        metadata.append({"key": key, "value": value})

    translation_unit_raw = reader.read_u16("desc.translationUnit")
    rotation_unit_raw = reader.read_u16("desc.rotationUnit")
    coord_raw = (
        reader.read_u16("desc.coordinateSystem.xAxis"),
        reader.read_u16("desc.coordinateSystem.yAxis"),
        reader.read_u16("desc.coordinateSystem.zAxis"),
    )
    lod_count = reader.read_u16("desc.lodCount")
    max_lod = reader.read_u16("desc.maxLOD")
    complexity = reader.read_str("desc.complexity")
    db_name = reader.read_str("desc.dbName")

    if archetype_raw not in ARCHETYPE_MAP:
        warnings.append(f"Unrecognized archetype enum value: {archetype_raw}")
    if gender_raw not in GENDER_MAP:
        warnings.append(f"Unrecognized gender enum value: {gender_raw}")
    if translation_unit_raw not in TRANSLATION_UNIT_MAP:
        warnings.append(f"Unrecognized translationUnit enum value: {translation_unit_raw}")
    if rotation_unit_raw not in ROTATION_UNIT_MAP:
        warnings.append(f"Unrecognized rotationUnit enum value: {rotation_unit_raw}")
    for axis_name, axis_val in zip(("xAxis", "yAxis", "zAxis"), coord_raw):
        if axis_val not in DIRECTION_MAP:
            warnings.append(f"Unrecognized coordinateSystem.{axis_name} value: {axis_val}")

    if expect_exact_end and reader.remaining != 0:
        warnings.append(
            f"Descriptor section has {reader.remaining} trailing unparsed byte(s)"
        )

    descriptor = {
        "name": name,
        "archetype": ARCHETYPE_MAP.get(archetype_raw, f"unknown({archetype_raw})"),
        "gender": GENDER_MAP.get(gender_raw, f"unknown({gender_raw})"),
        "age": age,
        "metadata": metadata,
        "metadata_count": len(metadata),
        "translation_unit": TRANSLATION_UNIT_MAP.get(
            translation_unit_raw, f"unknown({translation_unit_raw})"
        ),
        "rotation_unit": ROTATION_UNIT_MAP.get(
            rotation_unit_raw, f"unknown({rotation_unit_raw})"
        ),
        "coordinate_system": {
            "x_axis": DIRECTION_MAP.get(coord_raw[0], f"unknown({coord_raw[0]})"),
            "y_axis": DIRECTION_MAP.get(coord_raw[1], f"unknown({coord_raw[1]})"),
            "z_axis": DIRECTION_MAP.get(coord_raw[2], f"unknown({coord_raw[2]})"),
        },
        "lod_count": lod_count,
        "max_lod": max_lod,
        "complexity": complexity,
        "db_name": db_name,
    }
    return descriptor, warnings, reader.pos


def _parse_descriptor_ext(data: bytes, file_version: int) -> tuple[dict[str, Any], list[str]]:
    warnings: list[str] = []
    reader = _BoundedBinaryReader(data)
    rot_seq_raw = reader.read_u32("dsce.rotationSequence")
    rot_sign_raw = [
        reader.read_i32("dsce.rotationSign.x"),
        reader.read_i32("dsce.rotationSign.y"),
        reader.read_i32("dsce.rotationSign.z"),
    ]
    winding: str | None = None
    if file_version >= 8 or reader.remaining >= 1:
        winding_raw = reader.read_u8("dsce.faceWindingOrder")
        winding = FACE_WINDING_MAP.get(winding_raw, f"unknown({winding_raw})")
        if winding_raw not in FACE_WINDING_MAP:
            warnings.append(f"Unrecognized faceWindingOrder value: {winding_raw}")

    if rot_seq_raw not in ROTATION_SEQUENCE_MAP:
        warnings.append(f"Unrecognized rotationSequence value: {rot_seq_raw}")
    for idx, sign in enumerate(rot_sign_raw):
        if sign not in (-1, 1):
            warnings.append(f"Non-unit rotationSign[{idx}] value: {sign}")

    if reader.remaining != 0:
        warnings.append(f"DescriptorExt section has {reader.remaining} unparsed byte(s)")

    return (
        {
            "rotation_sequence": ROTATION_SEQUENCE_MAP.get(
                rot_seq_raw, f"unknown({rot_seq_raw})"
            ),
            "rotation_sign": rot_sign_raw,
            "face_winding_order": winding,
        },
        warnings,
    )


def _parse_definition_summary(
    data: bytes,
    *,
    max_mesh_names_returned: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Parse RawDefinition header tables and hierarchy without dumping dense arrays."""
    reader = _BoundedBinaryReader(data)
    lod_mappings = [reader.read_lod_mapping(f"defn.lodMapping[{i}]") for i in range(4)]

    gui_controls = reader.read_vec_str("defn.guiControlNames")
    raw_controls = reader.read_vec_str("defn.rawControlNames")
    joints = reader.read_vec_str("defn.jointNames")
    blend_shapes = reader.read_vec_str("defn.blendShapeChannelNames")
    animated_maps = reader.read_vec_str("defn.animatedMapNames")
    meshes = reader.read_vec_str("defn.meshNames")

    mesh_bs_from = reader.read_vec_u16("defn.meshBlendShapeChannelMapping.from")
    mesh_bs_to = reader.read_vec_u16("defn.meshBlendShapeChannelMapping.to")
    joint_hierarchy = reader.read_vec_u16("defn.jointHierarchy")

    summary = {
        "gui_control_count": len(gui_controls),
        "raw_control_count": len(raw_controls),
        "joint_count": len(joints),
        "blend_shape_channel_count": len(blend_shapes),
        "animated_map_count": len(animated_maps),
        "mesh_count": len(meshes),
        "mesh_blend_shape_mapping_count": len(mesh_bs_from),
        "joint_hierarchy_count": len(joint_hierarchy),
        "mesh_names": meshes[:max_mesh_names_returned],
        "mesh_names_truncated": len(meshes) > max_mesh_names_returned,
        "sample_joint_names": joints[:16],
        "lod_mapping_row_counts": [len(m["rows"]) for m in lod_mappings],
        "lod_mapping_lods": [m["lods"] for m in lod_mappings],
        "parsed_prefix_bytes": reader.pos,
        "remaining_neutral_transform_bytes": reader.remaining,
    }
    validation_inputs = {
        "lod_mappings": lod_mappings,
        "gui_controls": gui_controls,
        "raw_controls": raw_controls,
        "joints": joints,
        "blend_shapes": blend_shapes,
        "animated_maps": animated_maps,
        "meshes": meshes,
        "mesh_bs_from": mesh_bs_from,
        "mesh_bs_to": mesh_bs_to,
        "joint_hierarchy": joint_hierarchy,
    }
    return summary, validation_inputs


def _validate_definition_semantics(
    defn_inputs: dict[str, Any],
    lod_count: int,
) -> list[dict[str, str]]:
    checks: list[dict[str, str]] = []
    joints: list[str] = defn_inputs["joints"]
    meshes: list[str] = defn_inputs["meshes"]
    blend_shapes: list[str] = defn_inputs["blend_shapes"]
    mesh_bs_from: list[int] = defn_inputs["mesh_bs_from"]
    mesh_bs_to: list[int] = defn_inputs["mesh_bs_to"]
    joint_hierarchy: list[int] = defn_inputs["joint_hierarchy"]
    lod_mappings: list[dict[str, Any]] = defn_inputs["lod_mappings"]

    # 1. Joint hierarchy count & bounds & cycle check
    joint_count = len(joints)
    if joint_count == 0 and len(joint_hierarchy) == 0:
        checks.append(
            {
                "name": "joint_hierarchy",
                "status": "pass",
                "detail": "Zero joints and empty hierarchy table.",
            }
        )
    elif len(joint_hierarchy) != joint_count:
        checks.append(
            {
                "name": "joint_hierarchy",
                "status": "fail",
                "detail": f"jointHierarchy length ({len(joint_hierarchy)}) != jointNames count ({joint_count})",
            }
        )
    else:
        bad_parents = [
            (i, p) for i, p in enumerate(joint_hierarchy) if p >= joint_count
        ]
        if bad_parents:
            checks.append(
                {
                    "name": "joint_hierarchy",
                    "status": "fail",
                    "detail": f"Out-of-range parent index in jointHierarchy: {bad_parents[0]}",
                }
            )
        else:
            roots = [i for i, p in enumerate(joint_hierarchy) if p == i]
            cycle_found: int | None = None
            state = [0] * joint_count  # 0=unvisited, 1=visiting, 2=done
            for start in range(joint_count):
                if state[start] != 0:
                    continue
                cur = start
                path: list[int] = []
                while True:
                    state[cur] = 1
                    path.append(cur)
                    parent = joint_hierarchy[cur]
                    if parent == cur:
                        break
                    if state[parent] == 1:
                        cycle_found = parent
                        break
                    if state[parent] == 2:
                        break
                    cur = parent
                for node in path:
                    state[node] = 2
                if cycle_found is not None:
                    break
            if cycle_found is not None:
                checks.append(
                    {
                        "name": "joint_hierarchy",
                        "status": "fail",
                        "detail": f"Cycle detected in jointHierarchy involving joint index {cycle_found}",
                    }
                )
            elif not roots:
                checks.append(
                    {
                        "name": "joint_hierarchy",
                        "status": "fail",
                        "detail": "No root self-parent joint found in jointHierarchy",
                    }
                )
            else:
                root_names = [joints[i] for i in roots[:5]]
                checks.append(
                    {
                        "name": "joint_hierarchy",
                        "status": "pass",
                        "detail": f"{joint_count} joints acyclic; {len(roots)} root(s): {root_names}",
                    }
                )

    # 2. Mesh-to-blendshape mapping lengths and bounds
    if len(mesh_bs_from) != len(mesh_bs_to):
        checks.append(
            {
                "name": "mesh_blendshape_mapping",
                "status": "fail",
                "detail": f"Mismatched mapping array lengths: from={len(mesh_bs_from)}, to={len(mesh_bs_to)}",
            }
        )
    else:
        bad_mesh = next((m for m in mesh_bs_from if m >= len(meshes)), None)
        bad_bs = next((b for b in mesh_bs_to if b >= len(blend_shapes)), None)
        if bad_mesh is not None:
            checks.append(
                {
                    "name": "mesh_blendshape_mapping",
                    "status": "fail",
                    "detail": f"Mesh index {bad_mesh} exceeds meshCount {len(meshes)}",
                }
            )
        elif bad_bs is not None:
            checks.append(
                {
                    "name": "mesh_blendshape_mapping",
                    "status": "fail",
                    "detail": f"BlendShapeChannel index {bad_bs} exceeds blendShapeCount {len(blend_shapes)}",
                }
            )
        else:
            checks.append(
                {
                    "name": "mesh_blendshape_mapping",
                    "status": "pass",
                    "detail": f"{len(mesh_bs_from)} valid mesh-to-blendshape channel mapping(s)",
                }
            )

    # 3. LOD mappings vs lodCount
    lod_issues: list[str] = []
    for map_idx, mapping in enumerate(lod_mappings):
        lods = mapping["lods"]
        rows = mapping["rows"]
        if lods and any(row_idx >= len(rows) for row_idx in lods):
            lod_issues.append(
                f"lodMapping[{map_idx}] has LOD row pointer >= {len(rows)}"
            )
        if lods and lod_count and len(lods) != lod_count:
            lod_issues.append(
                f"lodMapping[{map_idx}] lods len ({len(lods)}) != desc.lodCount ({lod_count})"
            )
    if lod_issues:
        checks.append(
            {
                "name": "lod_mappings",
                "status": "warn",
                "detail": "; ".join(lod_issues),
            }
        )
    else:
        checks.append(
            {
                "name": "lod_mappings",
                "status": "pass",
                "detail": f"All 4 LODMapping tables structurally consistent (lodCount={lod_count})",
            }
        )

    # 4. Duplicate name check on primary tables
    dup_tables: list[str] = []
    for tbl_name, tbl_vals in (
        ("jointNames", joints),
        ("meshNames", meshes),
        ("blendShapeChannelNames", blend_shapes),
        ("rawControlNames", defn_inputs["raw_controls"]),
    ):
        if len(tbl_vals) != len(set(tbl_vals)):
            dup_tables.append(tbl_name)
    if dup_tables:
        checks.append(
            {
                "name": "unique_identifiers",
                "status": "warn",
                "detail": f"Duplicate identifier strings detected in: {', '.join(dup_tables)}",
            }
        )
    else:
        checks.append(
            {
                "name": "unique_identifiers",
                "status": "pass",
                "detail": "Joint, mesh, blendshape, and raw control names are unique.",
            }
        )

    return checks


def _compute_file_sha256(file_obj: Any) -> str:
    file_obj.seek(0)
    digest = hashlib.file_digest(file_obj, "sha256")
    return digest.hexdigest()


def _parse_modern_index_table(
    file_obj: Any,
    file_size: int,
    *,
    max_index_entries: int,
) -> tuple[list[IndexEntry], int, list[str]]:
    warnings: list[str] = []
    count_raw = file_obj.read(4)
    if len(count_raw) != 4:
        raise DnaParseError(
            "truncated_index_table",
            "File ended before IndexTable entry count could be read",
        )
    (count,) = _U32_STRUCT.unpack(count_raw)
    if count == 0:
        raise DnaParseError("empty_index_table", "IndexTable entry count is 0")
    if count > max_index_entries:
        raise DnaParseError(
            "index_table_limit_exceeded",
            f"IndexTable count {count} exceeds configured cap {max_index_entries}",
        )

    table_bytes_len = count * _INDEX_ENTRY_STRUCT.size
    table_end = 7 + 4 + table_bytes_len
    if table_end > file_size:
        raise DnaParseError(
            "truncated_index_table",
            f"IndexTable requires {table_end} bytes, but file size is {file_size}",
        )

    raw_table = file_obj.read(table_bytes_len)
    if len(raw_table) != table_bytes_len:
        raise DnaParseError(
            "truncated_index_table",
            f"Expected {table_bytes_len} IndexTable bytes, read {len(raw_table)}",
        )

    entries: list[IndexEntry] = []
    seen_ids: set[str] = set()
    for idx in range(count):
        id_bytes, ver_maj, ver_min, offset, size = _INDEX_ENTRY_STRUCT.unpack_from(
            raw_table, idx * _INDEX_ENTRY_STRUCT.size
        )
        try:
            layer_id = id_bytes.decode("ascii")
        except UnicodeDecodeError as exc:
            raise DnaParseError(
                "invalid_layer_id",
                f"IndexTable entry {idx} has non-ASCII layer ID: {id_bytes!r}",
            ) from exc
        if not all(32 <= ord(ch) <= 126 for ch in layer_id):
            raise DnaParseError(
                "invalid_layer_id",
                f"IndexTable entry {idx} has non-printable layer ID: {layer_id!r}",
            )
        if layer_id in seen_ids:
            raise DnaParseError(
                "duplicate_layer_id",
                f"Duplicate layer ID '{layer_id}' in IndexTable",
            )
        seen_ids.add(layer_id)

        if size > 0 and offset < table_end:
            raise DnaParseError(
                "invalid_section_offset",
                f"Layer '{layer_id}' offset {offset} overlaps header/IndexTable (ends at {table_end})",
            )
        if offset > file_size or size > file_size or offset + size > file_size:
            raise DnaParseError(
                "section_out_of_bounds",
                f"Layer '{layer_id}' span [{offset}, {offset + size}) exceeds file size {file_size}",
            )
        if layer_id not in KNOWN_MODERN_LAYERS:
            warnings.append(f"Unknown IndexTable layer identifier: '{layer_id}'")
        entries.append(
            IndexEntry(
                layer_id=layer_id,
                version_major=ver_maj,
                version_minor=ver_min,
                offset=offset,
                size=size,
            )
        )

    # Check non-overlapping spans for non-empty layers
    non_empty = sorted(
        (e for e in entries if e.size > 0), key=lambda item: (item.offset, item.size)
    )
    prev_end = table_end
    for entry in non_empty:
        if entry.offset < prev_end:
            raise DnaParseError(
                "overlapping_sections",
                f"Layer '{entry.layer_id}' offset {entry.offset} overlaps prior section end {prev_end}",
            )
        prev_end = entry.offset + entry.size

    if prev_end < file_size:
        warnings.append(
            f"File contains {file_size - prev_end} unindexed trailing byte(s) after last layer"
        )

    return entries, table_end, warnings


def _read_bounded_slice(
    file_obj: Any, offset: int, size: int, max_bytes: int, label: str
) -> bytes:
    if size == 0:
        return b""
    if size > max_bytes:
        raise DnaParseError(
            "section_size_limit_exceeded",
            f"Section '{label}' size {size} exceeds parse cap {max_bytes}",
        )
    file_obj.seek(offset)
    data = file_obj.read(size)
    if len(data) != size:
        raise DnaParseError(
            "truncated_section",
            f"Expected {size} bytes reading section '{label}' at offset {offset}, read {len(data)}",
        )
    return data


def _inspect_open_file(
    canonical_path: Path,
    file_obj: Any,
    *,
    config: RuntimeConfig,
    include_definition: bool,
    compute_sha256: bool,
) -> tuple[dict[str, Any], dict[str, Any] | None, list[str]]:
    st = os.fstat(file_obj.fileno())
    if not stat.S_ISREG(st.st_mode):
        raise DnaParseError("not_regular_file", f"Target is not a regular file: {canonical_path}")

    file_size = st.st_size
    if file_size > config.max_dna_file_bytes:
        raise DnaParseError(
            "file_too_large",
            f"File size {file_size} exceeds limit {config.max_dna_file_bytes} bytes",
        )
    if file_size < _HEADER_STRUCT.size:
        raise DnaParseError(
            "truncated_header",
            f"File size {file_size} is smaller than 7-byte DNA header",
        )

    header_raw = file_obj.read(_HEADER_STRUCT.size)
    if len(header_raw) != _HEADER_STRUCT.size:
        raise DnaParseError("truncated_header", "Could not read 7-byte DNA header")
    sig, generation, version = _HEADER_STRUCT.unpack(header_raw)

    if sig != DNA_SIGNATURE:
        raise DnaParseError(
            "invalid_magic",
            f"Invalid DNA magic bytes {sig!r}; expected {DNA_SIGNATURE!r}",
        )
    if generation != SUPPORTED_GENERATION:
        raise DnaParseError(
            "unsupported_generation",
            f"Unsupported DNA generation {generation}; only generation {SUPPORTED_GENERATION} is supported",
        )
    if not (SUPPORTED_MIN_VERSION <= version <= SUPPORTED_MAX_VERSION):
        raise DnaParseError(
            "unsupported_version",
            f"Unsupported DNA version {generation}.{version}; supported range is {SUPPORTED_GENERATION}.{SUPPORTED_MIN_VERSION}-{SUPPORTED_GENERATION}.{SUPPORTED_MAX_VERSION}",
        )

    warnings: list[str] = []
    descriptor: dict[str, Any] | None = None
    descriptor_ext: dict[str, Any] | None = None
    definition_summary: dict[str, Any] | None = None
    definition_validation_inputs: dict[str, Any] | None = None
    layers_payload: list[dict[str, Any]] = []
    layout_type = "legacy_section_lookup_v2_1" if version == 1 else "modern_index_table"
    eof_marker_valid: bool | None = None

    if version == 1:
        table_size = _LEGACY_TABLE_STRUCT.size
        min_v1_size = _HEADER_STRUCT.size + table_size + len(DNA_EOF_MARKER)
        if file_size < min_v1_size:
            raise DnaParseError(
                "truncated_legacy_file",
                f"Legacy v2.1 DNA requires at least {min_v1_size} bytes, got {file_size}",
            )
        raw_offsets = file_obj.read(table_size)
        if len(raw_offsets) != table_size:
            raise DnaParseError("truncated_legacy_table", "Truncated v2.1 SectionLookupTable")
        offsets = _LEGACY_TABLE_STRUCT.unpack(raw_offsets)

        file_obj.seek(file_size - len(DNA_EOF_MARKER))
        eof_bytes = file_obj.read(len(DNA_EOF_MARKER))
        if eof_bytes != DNA_EOF_MARKER:
            raise DnaParseError(
                "invalid_eof_marker",
                f"Legacy v2.1 DNA missing trailing 'AND' EOF marker (found {eof_bytes!r})",
            )
        eof_marker_valid = True

        data_start = _HEADER_STRUCT.size + table_size
        data_end = file_size - len(DNA_EOF_MARKER)
        for sec_name, off in zip(LEGACY_SECTION_ORDER, offsets):
            if off != 0 and (off < data_start or off >= data_end):
                raise DnaParseError(
                    "invalid_section_offset",
                    f"Legacy v2.1 section '{sec_name}' offset {off} outside valid data range [{data_start}, {data_end})",
                )
            layers_payload.append(
                {
                    "id": sec_name,
                    "offset": off,
                    "size": None,
                    "present": off != 0,
                }
            )

        desc_off = offsets[0]
        defn_off = offsets[1]
        if desc_off == 0:
            warnings.append("Legacy v2.1 SectionLookupTable descriptor offset is 0.")
        else:
            later = [o for o in offsets if o > desc_off]
            desc_bound = min([data_end, *later]) - desc_off
            desc_slice = _read_bounded_slice(
                file_obj,
                desc_off,
                min(desc_bound, config.max_section_parse_bytes),
                config.max_section_parse_bytes,
                "descriptor",
            )
            descriptor, desc_warnings, _ = _parse_descriptor(
                desc_slice,
                expect_exact_end=False,
                max_metadata_entries=MAX_METADATA_ENTRIES,
            )
            warnings.extend(desc_warnings)

        if include_definition and defn_off != 0:
            later_defn = [o for o in (offsets[2], offsets[7]) if o > defn_off]
            defn_bound = min([data_end, *later_defn]) - defn_off
            if defn_bound > config.max_section_parse_bytes:
                warnings.append(
                    f"Definition slice bounded at {config.max_section_parse_bytes} bytes (full slice {defn_bound})"
                )
                defn_bound = config.max_section_parse_bytes
            defn_slice = _read_bounded_slice(
                file_obj, defn_off, defn_bound, config.max_section_parse_bytes, "definition"
            )
            definition_summary, definition_validation_inputs = _parse_definition_summary(
                defn_slice,
                max_mesh_names_returned=MAX_MESH_NAMES_RETURNED,
            )
    else:
        entries, _table_end, table_warnings = _parse_modern_index_table(
            file_obj,
            file_size,
            max_index_entries=MAX_INDEX_ENTRIES,
        )
        warnings.extend(table_warnings)
        layers_payload = [e.to_dict() for e in entries]
        entry_map = {e.layer_id: e for e in entries}

        desc_entry = entry_map.get("desc")
        if desc_entry is None:
            raise DnaParseError(
                "missing_descriptor_layer",
                "Modern DNA file is missing mandatory 'desc' layer in IndexTable",
            )
        if desc_entry.size == 0:
            raise DnaParseError(
                "empty_descriptor_layer",
                "Modern DNA file has 0-byte 'desc' layer",
            )
        desc_bytes = _read_bounded_slice(
            file_obj,
            desc_entry.offset,
            desc_entry.size,
            config.max_section_parse_bytes,
            "desc",
        )
        descriptor, desc_warnings, _ = _parse_descriptor(
            desc_bytes,
            expect_exact_end=True,
            max_metadata_entries=MAX_METADATA_ENTRIES,
        )
        warnings.extend(desc_warnings)

        dsce_entry = entry_map.get("dsce")
        if dsce_entry is not None and dsce_entry.size > 0:
            dsce_bytes = _read_bounded_slice(
                file_obj,
                dsce_entry.offset,
                dsce_entry.size,
                config.max_section_parse_bytes,
                "dsce",
            )
            descriptor_ext, dsce_warnings = _parse_descriptor_ext(dsce_bytes, version)
            warnings.extend(dsce_warnings)

        if include_definition:
            defn_entry = entry_map.get("defn")
            if defn_entry is None:
                warnings.append("Modern DNA IndexTable does not include a 'defn' layer.")
            elif defn_entry.size == 0:
                warnings.append("Modern DNA 'defn' layer is empty (0 bytes).")
            elif defn_entry.size > config.max_section_parse_bytes:
                warnings.append(
                    f"'defn' layer size ({defn_entry.size} bytes) exceeds max_section_parse_bytes ({config.max_section_parse_bytes}); skipping definition parse."
                )
            else:
                defn_bytes = _read_bounded_slice(
                    file_obj,
                    defn_entry.offset,
                    defn_entry.size,
                    config.max_section_parse_bytes,
                    "defn",
                )
                definition_summary, definition_validation_inputs = _parse_definition_summary(
                    defn_bytes,
                    max_mesh_names_returned=MAX_MESH_NAMES_RETURNED,
                )

    sha256 = _compute_file_sha256(file_obj) if compute_sha256 else None

    result: dict[str, Any] = {
        "file_path": str(canonical_path),
        "file_name": canonical_path.name,
        "file_size_bytes": file_size,
        "sha256": sha256,
        "format": {
            "signature": "DNA",
            "generation": generation,
            "version": version,
            "version_label": f"{generation}.{version}",
            "layout": layout_type,
            "eof_marker_valid": eof_marker_valid,
            "is_legacy": version == 1,
            "is_modern": version >= 2,
        },
        "layers": layers_payload,
        "layer_count": len(layers_payload),
        "descriptor": descriptor,
        "descriptor_ext": descriptor_ext,
        "definition_summary": definition_summary,
        "warnings": warnings,
        "inspection_mode": "read_only_native_structural",
    }
    return result, definition_validation_inputs, warnings


def inspect_dna(
    raw_path: str | Path,
    *,
    config: RuntimeConfig,
    include_definition: bool = True,
    compute_sha256: bool = True,
) -> dict[str, Any]:
    """Safely inspect a `.dna` file within configured roots without dumping geometry."""
    canonical = validate_filesystem_path(
        raw_path,
        config.allowed_roots,
        allowed_extensions=(".dna",),
        must_exist=True,
        allow_dir=False,
    )
    with canonical.open("rb") as f:
        result, _defn_inputs, _warnings = _inspect_open_file(
            canonical,
            f,
            config=config,
            include_definition=include_definition,
            compute_sha256=compute_sha256,
        )
    return result


def validate_dna(
    raw_path: str | Path,
    *,
    config: RuntimeConfig,
    strict: bool = False,
) -> dict[str, Any]:
    """Perform bounded structural validation on a `.dna` file.

    Returns a structured verdict separating what can be verified statically
    from what requires RigLogic / Unreal runtime semantic validation.
    """
    checks: list[dict[str, str]] = []
    try:
        canonical = validate_filesystem_path(
            raw_path,
            config.allowed_roots,
            allowed_extensions=(".dna",),
            must_exist=True,
            allow_dir=False,
        )
    except SecurityError as exc:
        return {
            "valid": False,
            "status": "rejected",
            "file_path": str(raw_path),
            "error_code": "security_validation_failed",
            "error": str(exc),
            "checks": [
                {
                    "name": "path_security",
                    "status": "fail",
                    "detail": str(exc),
                }
            ],
            "warnings": [],
            "validation_scope": "structural_binary_and_header_metadata",
            "semantic_riglogic_validated": False,
            "semantic_limitation_note": (
                "Full semantic rig validation requires RigLogic runtime evaluation or UE MetaHuman plugins."
            ),
        }

    checks.append(
        {
            "name": "path_security",
            "status": "pass",
            "detail": f"Contained within approved root: {canonical}",
        }
    )

    try:
        with canonical.open("rb") as f:
            inspection, defn_inputs, parse_warnings = _inspect_open_file(
                canonical,
                f,
                config=config,
                include_definition=True,
                compute_sha256=True,
            )
    except DnaParseError as exc:
        checks.append(
            {
                "name": "binary_structure",
                "status": "fail",
                "detail": f"[{exc.code}] {exc.message}",
            }
        )
        return {
            "valid": False,
            "status": "invalid",
            "file_path": str(canonical),
            "error_code": exc.code,
            "error": exc.message,
            "checks": checks,
            "warnings": [],
            "validation_scope": "structural_binary_and_header_metadata",
            "semantic_riglogic_validated": False,
            "semantic_limitation_note": (
                "File failed binary framing/table/descriptor structural validation before semantic analysis."
            ),
        }

    fmt = inspection["format"]
    checks.append(
        {
            "name": "binary_header_and_tables",
            "status": "pass",
            "detail": (
                f"DNA v{fmt['version_label']} ({fmt['layout']}), "
                f"{inspection['layer_count']} layer entries, "
                f"{inspection['file_size_bytes']} bytes"
            ),
        }
    )

    desc = inspection.get("descriptor") or {}
    lod_count = int(desc.get("lod_count") or 0)
    if defn_inputs is not None:
        checks.extend(_validate_definition_semantics(defn_inputs, lod_count))
    else:
        checks.append(
            {
                "name": "definition_tables",
                "status": "warn",
                "detail": "Definition tables were not parsed or missing; definition checks skipped.",
            }
        )

    if parse_warnings:
        for warning in parse_warnings:
            checks.append({"name": "parser_warning", "status": "warn", "detail": warning})

    has_fail = any(c["status"] == "fail" for c in checks)
    has_warn = any(c["status"] == "warn" for c in checks)
    valid = (not has_fail) and (not strict or not has_warn)

    return {
        "valid": valid,
        "status": "valid" if valid else ("invalid_strict" if not has_fail else "invalid"),
        "strict": strict,
        "file_path": inspection["file_path"],
        "file_name": inspection["file_name"],
        "file_size_bytes": inspection["file_size_bytes"],
        "sha256": inspection["sha256"],
        "version": fmt["version_label"],
        "layout": fmt["layout"],
        "layer_count": inspection["layer_count"],
        "descriptor": desc,
        "descriptor_ext": inspection.get("descriptor_ext"),
        "definition_summary": inspection.get("definition_summary"),
        "checks": checks,
        "warnings": parse_warnings,
        "validation_scope": "structural_binary_and_header_metadata",
        "semantic_riglogic_validated": False,
        "semantic_limitation_note": (
            "Pure-Python inspector validates binary framing, IndexTable/SectionLookupTable bounds, "
            "descriptor metadata, LOD mappings, mesh/blendshape mapping bounds, and joint hierarchy "
            "acyclicity. Runtime RigLogic behavioral evaluation, skin weight normalization, and vertex "
            "topology integrity require RigLogic/DNACalib or Unreal Engine runtime."
        ),
        "compatibility_note": (
            "Verified directly against installed UE 5.8.4 ArchetypeDNA v2.5 assets; "
            "v2.1-v2.4 and v2.6-v2.8 structural decoders are derived from SDK headers."
        ),
    }
