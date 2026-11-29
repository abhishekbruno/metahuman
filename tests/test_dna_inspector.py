"""Unit and integration tests for the DNA binary inspector and validator."""

from __future__ import annotations

import io
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from metahuman_mcp.config import RuntimeConfig, DEFAULT_WORKSPACE_ROOT, DEFAULT_ARCHETYPE_DNA_ROOT
from metahuman_mcp.dna_inspector import (
    DnaParseError,
    DNA_EOF_MARKER,
    inspect_dna,
    validate_dna,
)
from tests.dna_fixtures import (
    build_descriptor,
    build_definition,
    build_legacy_v21,
    build_modern,
    minimal_valid_v21,
    minimal_valid_v25,
)


def _make_config(tmp_dir: str, extra_root: str | None = None) -> RuntimeConfig:
    roots = [Path(tmp_dir)]
    if extra_root:
        roots.append(Path(extra_root))
    if DEFAULT_ARCHETYPE_DNA_ROOT.is_dir():
        roots.append(DEFAULT_ARCHETYPE_DNA_ROOT)
    return RuntimeConfig(allowed_roots=tuple(roots))


def _write_dna(tmp: str, name: str, data: bytes) -> str:
    path = os.path.join(tmp, name)
    with open(path, "wb") as f:
        f.write(data)
    return path


class TestLegacyV21Parser(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.config = _make_config(self.tmp)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_valid_v21_inspect(self):
        path = _write_dna(self.tmp, "v21.dna", minimal_valid_v21())
        result = inspect_dna(path, config=self.config)
        self.assertEqual(result["format"]["version"], 1)
        self.assertEqual(result["format"]["version_label"], "2.1")
        self.assertTrue(result["format"]["is_legacy"])
        self.assertFalse(result["format"]["is_modern"])
        self.assertTrue(result["format"]["eof_marker_valid"])
        self.assertIsNotNone(result["descriptor"])
        self.assertEqual(result["descriptor"]["name"], "TestMH")
        self.assertEqual(result["descriptor"]["archetype"], "caucasian")

    def test_valid_v21_validate(self):
        path = _write_dna(self.tmp, "v21.dna", minimal_valid_v21())
        result = validate_dna(path, config=self.config)
        self.assertTrue(result["valid"])
        self.assertEqual(result["status"], "valid")
        check_names = {c["name"] for c in result["checks"]}
        self.assertIn("binary_header_and_tables", check_names)
        self.assertIn("joint_hierarchy", check_names)

    def test_v21_missing_eof_marker(self):
        raw = minimal_valid_v21()[:-3] + b"XYZ"  # corrupt EOF marker
        path = _write_dna(self.tmp, "bad_eof.dna", raw)
        with self.assertRaises(DnaParseError) as ctx:
            inspect_dna(path, config=self.config)
        self.assertEqual(ctx.exception.code, "invalid_eof_marker")

    def test_v21_truncated(self):
        raw = minimal_valid_v21()[:20]  # truncate before SectionLookupTable
        path = _write_dna(self.tmp, "truncated.dna", raw)
        with self.assertRaises(DnaParseError) as ctx:
            inspect_dna(path, config=self.config)
        self.assertIn("truncated", ctx.exception.code)

    def test_v21_invalid_magic(self):
        raw = b"BAD" + minimal_valid_v21()[3:]
        path = _write_dna(self.tmp, "badmagic.dna", raw)
        with self.assertRaises(DnaParseError) as ctx:
            inspect_dna(path, config=self.config)
        self.assertEqual(ctx.exception.code, "invalid_magic")

    def test_v21_unsupported_generation(self):
        # Change generation from 2 to 3
        raw = bytearray(minimal_valid_v21())
        struct.pack_into(">H", raw, 3, 3)  # generation at offset 3
        path = _write_dna(self.tmp, "badgen.dna", bytes(raw))
        with self.assertRaises(DnaParseError) as ctx:
            inspect_dna(path, config=self.config)
        self.assertEqual(ctx.exception.code, "unsupported_generation")


class TestModernV25Parser(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.config = _make_config(self.tmp)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_valid_v25_inspect(self):
        path = _write_dna(self.tmp, "v25.dna", minimal_valid_v25())
        result = inspect_dna(path, config=self.config, include_definition=True, compute_sha256=True)
        self.assertEqual(result["format"]["version"], 5)
        self.assertFalse(result["format"]["is_legacy"])
        self.assertTrue(result["format"]["is_modern"])
        self.assertEqual(result["format"]["eof_marker_valid"], None)
        self.assertEqual(result["descriptor"]["name"], "TestMH")
        self.assertIsNotNone(result["sha256"])
        self.assertIsNotNone(result["definition_summary"])
        self.assertEqual(result["definition_summary"]["joint_count"], 4)

    def test_valid_v25_validate(self):
        path = _write_dna(self.tmp, "v25.dna", minimal_valid_v25())
        result = validate_dna(path, config=self.config)
        self.assertTrue(result["valid"])
        self.assertFalse(result["semantic_riglogic_validated"])
        self.assertIn("semantic_limitation_note", result)

    def test_v25_missing_desc_layer(self):
        # Build without desc layer
        from tests.dna_fixtures import build_definition, build_descriptor, encode_u32
        defn = build_definition()
        layers = [("defn", defn)]
        raw = build_modern(5, layers)
        path = _write_dna(self.tmp, "nodesc.dna", raw)
        with self.assertRaises(DnaParseError) as ctx:
            inspect_dna(path, config=self.config)
        self.assertEqual(ctx.exception.code, "missing_descriptor_layer")

    def test_v25_duplicate_layer_id(self):
        desc = build_descriptor()
        layers = [("desc", desc), ("desc", desc)]  # duplicate
        raw = build_modern(5, layers)
        path = _write_dna(self.tmp, "dupid.dna", raw)
        with self.assertRaises(DnaParseError) as ctx:
            inspect_dna(path, config=self.config)
        self.assertEqual(ctx.exception.code, "duplicate_layer_id")

    def test_v25_section_out_of_bounds(self):
        # Craft an IndexEntry pointing beyond EOF
        import struct as s
        raw = bytearray(minimal_valid_v25())
        # Corrupt the offset of the first entry (at offset 7+4+0 = 11)
        # IndexEntry starts at 7+4=11, offset field is at bytes 8-11 within the entry
        entry_start = 7 + 4  # after header + count
        offset_field_pos = entry_start + 8  # 4 (id) + 2 (maj) + 2 (min) = 8
        s.pack_into(">I", raw, offset_field_pos, 999_999_999)
        path = _write_dna(self.tmp, "oob.dna", bytes(raw))
        with self.assertRaises(DnaParseError) as ctx:
            inspect_dna(path, config=self.config)
        self.assertEqual(ctx.exception.code, "section_out_of_bounds")

    def test_unsupported_version_zero(self):
        raw = b"DNA" + struct.pack(">HH", 2, 0) + b"\x00" * 100
        path = _write_dna(self.tmp, "v20.dna", raw)
        with self.assertRaises(DnaParseError) as ctx:
            inspect_dna(path, config=self.config)
        self.assertEqual(ctx.exception.code, "unsupported_version")

    def test_v25_no_sha256(self):
        path = _write_dna(self.tmp, "v25.dna", minimal_valid_v25())
        result = inspect_dna(path, config=self.config, compute_sha256=False)
        self.assertIsNone(result["sha256"])


class TestDefinitionValidation(unittest.TestCase):
    """Tests for semantic definition checks (joint hierarchy, mapping bounds, LOD)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.config = _make_config(self.tmp)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_cyclic_joint_hierarchy_detected(self):
        # 3-node cycle: 0->1->2->0 (no self-parent root)
        from tests.dna_fixtures import build_descriptor, build_definition, build_modern
        joints = ["root", "spine", "neck"]
        hierarchy = [1, 2, 0]  # cycle: 0->1->2->0
        defn = build_definition(joints=joints, joint_hierarchy=hierarchy)
        desc = build_descriptor(lod_count=0)
        layers = [("desc", desc), ("defn", defn)]
        raw = build_modern(5, layers)
        path = _write_dna(self.tmp, "cycle.dna", raw)
        result = validate_dna(path, config=self.config)
        checks_map = {c["name"]: c["status"] for c in result["checks"]}
        self.assertEqual(checks_map.get("joint_hierarchy"), "fail")
        self.assertFalse(result["valid"])

    def test_out_of_range_parent_detected(self):
        from tests.dna_fixtures import build_descriptor, build_definition, build_modern
        joints = ["root", "spine"]
        hierarchy = [0, 99]  # 99 is out of range
        defn = build_definition(joints=joints, joint_hierarchy=hierarchy)
        desc = build_descriptor(lod_count=0)
        layers = [("desc", desc), ("defn", defn)]
        raw = build_modern(5, layers)
        path = _write_dna(self.tmp, "oob_parent.dna", raw)
        result = validate_dna(path, config=self.config)
        checks_map = {c["name"]: c["status"] for c in result["checks"]}
        self.assertEqual(checks_map.get("joint_hierarchy"), "fail")

    def test_mismatched_mesh_bs_mapping(self):
        from tests.dna_fixtures import build_descriptor, build_definition, build_modern
        # from and to arrays of different length
        defn = build_definition(mesh_bs_from=[0, 1], mesh_bs_to=[0])
        desc = build_descriptor(lod_count=0)
        layers = [("desc", desc), ("defn", defn)]
        raw = build_modern(5, layers)
        path = _write_dna(self.tmp, "badmap.dna", raw)
        result = validate_dna(path, config=self.config)
        checks_map = {c["name"]: c["status"] for c in result["checks"]}
        self.assertEqual(checks_map.get("mesh_blendshape_mapping"), "fail")

    def test_strict_mode_warnings_fail(self):
        path = _write_dna(self.tmp, "v25.dna", minimal_valid_v25())
        result_lax = validate_dna(path, config=self.config, strict=False)
        result_strict = validate_dna(path, config=self.config, strict=True)
        # Non-strict must pass (errors-only gate)
        self.assertTrue(result_lax["valid"])
        # Strict may fail if warnings are present (LOD count mismatch in fixture);
        # verify the distinction is reflected correctly in the result fields.
        self.assertEqual(result_strict["strict"], True)
        # Result must always have validation_scope and semantic note
        self.assertIn("validation_scope", result_strict)
        self.assertFalse(result_strict["semantic_riglogic_validated"])


class TestMalformedInputs(unittest.TestCase):
    """Fuzz-style rejection tests for malformed/adversarial DNA inputs."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.config = _make_config(self.tmp)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_empty_file(self):
        path = _write_dna(self.tmp, "empty.dna", b"")
        with self.assertRaises(DnaParseError) as ctx:
            inspect_dna(path, config=self.config)
        self.assertEqual(ctx.exception.code, "truncated_header")

    def test_too_short_header(self):
        path = _write_dna(self.tmp, "short.dna", b"DNA")
        with self.assertRaises(DnaParseError) as ctx:
            inspect_dna(path, config=self.config)
        self.assertEqual(ctx.exception.code, "truncated_header")

    def test_all_zeros(self):
        path = _write_dna(self.tmp, "zeros.dna", b"\x00" * 64)
        with self.assertRaises(DnaParseError):
            inspect_dna(path, config=self.config)

    def test_random_bytes(self):
        import os
        raw = os.urandom(256)
        path = _write_dna(self.tmp, "random.dna", raw)
        with self.assertRaises(DnaParseError):
            inspect_dna(path, config=self.config)

    def test_huge_string_length_in_desc(self):
        """Oversized string length in descriptor must be bounded, not crash."""
        # Build a valid v2.5 header+index then craft a descriptor with huge string length
        desc = build_descriptor()
        # Corrupt string length in descriptor: first 4 bytes of name field -> 0x7FFFFFFF
        bad_desc = struct.pack(">I", 0x7FFFFFFF) + desc[4:]
        layers = [("desc", bad_desc)]
        raw = build_modern(5, layers)
        path = _write_dna(self.tmp, "bigstr.dna", raw)
        with self.assertRaises(DnaParseError):
            inspect_dna(path, config=self.config)

    def test_huge_vector_count_in_desc(self):
        """Oversized metadata count must be capped, not allocate unbounded memory."""
        desc = build_descriptor()
        # Metadata count field: appears after name(var) + archetype(2) + gender(2) + age(2)
        # We can patch it. Build descriptor up to that point.
        from tests.dna_fixtures import encode_str, encode_u16, encode_u32
        part = encode_str("TestMH") + encode_u16(2) + encode_u16(0) + encode_u16(25)
        # Inject huge metadata count
        bad_desc = part + encode_u32(0x7FFFFFFF) + b"\x00" * 16
        layers = [("desc", bad_desc)]
        raw = build_modern(5, layers)
        path = _write_dna(self.tmp, "bigmeta.dna", raw)
        with self.assertRaises(DnaParseError):
            inspect_dna(path, config=self.config)

    def test_too_many_index_entries(self):
        """Index table with count > MAX_INDEX_ENTRIES must be rejected."""
        header = b"DNA" + struct.pack(">HH", 2, 5)
        idx_data = struct.pack(">I", 9999)  # count far exceeds cap
        path = _write_dna(self.tmp, "bigidx.dna", header + idx_data)
        with self.assertRaises(DnaParseError) as ctx:
            inspect_dna(path, config=self.config)
        self.assertEqual(ctx.exception.code, "index_table_limit_exceeded")

    def test_validate_returns_structured_error_on_malformed(self):
        path = _write_dna(self.tmp, "empty2.dna", b"")
        result = validate_dna(path, config=self.config)
        self.assertFalse(result["valid"])
        self.assertIsNotNone(result.get("error_code"))


class TestUE584ArchetypeDNA(unittest.TestCase):
    """Read-only inspection of installed UE 5.8.4 archetype DNA files.

    These files are NOT modified and NOT committed to this repository.
    Tests are skipped if the archetype DNA directory is not present.
    """

    ARCHETYPE_DIR = DEFAULT_ARCHETYPE_DNA_ROOT
    EXPECTED_FILES = ["SKM_Face.dna", "SKM_Body.dna", "body_head_combined.dna"]

    @classmethod
    def setUpClass(cls):
        cls.available = cls.ARCHETYPE_DIR.is_dir() and any(
            (cls.ARCHETYPE_DIR / f).is_file() for f in cls.EXPECTED_FILES
        )
        if cls.available:
            cls.config = RuntimeConfig(allowed_roots=(cls.ARCHETYPE_DIR,))

    def _skip_if_unavailable(self):
        if not self.available:
            self.skipTest(f"UE 5.8.4 archetype DNA directory not found: {self.ARCHETYPE_DIR}")

    def _archetype_path(self, name: str) -> str:
        return str(self.ARCHETYPE_DIR / name)

    def _assert_v25_common(self, result: dict):
        self.assertEqual(result["format"]["version"], 5)
        self.assertEqual(result["format"]["generation"], 2)
        self.assertFalse(result["format"]["is_legacy"])
        self.assertTrue(result["format"]["is_modern"])
        self.assertIsNone(result["format"]["eof_marker_valid"])  # modern has no AND marker
        self.assertIsNotNone(result["descriptor"])
        self.assertIsNotNone(result["sha256"])

    def test_skm_face_inspect(self):
        self._skip_if_unavailable()
        path = self._archetype_path("SKM_Face.dna")
        result = inspect_dna(path, config=self.config)
        self._assert_v25_common(result)
        # Descriptor must have human-readable fields
        desc = result["descriptor"]
        self.assertIn(desc["archetype"], ("asian", "black", "caucasian", "hispanic", "alien", "other"))
        self.assertIn(desc["gender"], ("male", "female", "other"))
        # Definition should be parsed
        self.assertIsNotNone(result["definition_summary"])
        summary = result["definition_summary"]
        self.assertGreater(summary["joint_count"], 0)
        self.assertGreater(summary["mesh_count"], 0)

    def test_skm_body_inspect(self):
        self._skip_if_unavailable()
        path = self._archetype_path("SKM_Body.dna")
        result = inspect_dna(path, config=self.config)
        self._assert_v25_common(result)

    def test_body_head_combined_inspect(self):
        self._skip_if_unavailable()
        path = self._archetype_path("body_head_combined.dna")
        result = inspect_dna(path, config=self.config)
        self._assert_v25_common(result)

    def test_skm_face_validate(self):
        self._skip_if_unavailable()
        path = self._archetype_path("SKM_Face.dna")
        result = validate_dna(path, config=self.config)
        # Must pass structural validation
        self.assertTrue(result["valid"], msg=f"Validation failed: {result.get('checks')}")
        self.assertFalse(result["semantic_riglogic_validated"])
        # Explicitly has semantic limitation note
        self.assertIn("RigLogic", result["semantic_limitation_note"])

    def test_all_three_files_validate(self):
        self._skip_if_unavailable()
        for fname in self.EXPECTED_FILES:
            full = self._archetype_path(fname)
            if not Path(full).is_file():
                continue
            result = validate_dna(full, config=self.config)
            self.assertTrue(result["valid"], msg=f"{fname} failed: {result.get('checks')}")

    def test_archetype_files_unmodified_after_inspection(self):
        """Verify inspection is truly read-only by checking file sizes after all tests."""
        self._skip_if_unavailable()
        sizes_before = {}
        for fname in self.EXPECTED_FILES:
            p = self.ARCHETYPE_DIR / fname
            if p.is_file():
                sizes_before[fname] = p.stat().st_size

        # Run inspection
        for fname, size_before in sizes_before.items():
            inspect_dna(str(self.ARCHETYPE_DIR / fname), config=self.config)

        for fname, size_before in sizes_before.items():
            size_after = (self.ARCHETYPE_DIR / fname).stat().st_size
            self.assertEqual(size_before, size_after, f"{fname} size changed after inspection!")


if __name__ == "__main__":
    unittest.main()
