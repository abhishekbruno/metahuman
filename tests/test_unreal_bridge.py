import unittest

from metahuman_mcp.unreal_bridge import _extract_toolset_names


class UnrealCatalogTests(unittest.TestCase):
    def test_native_editor_markdown_catalog(self):
        result = {"content": [{"type": "text", "text": (
            "- EditorToolset.LogsToolset: Reads editor logs.\n"
            "\n"
            "Details about the toolset.\n"
            "- MetaHumanGenerator.MetaHumanToolset: MetaHuman tools."
        )}]}
        self.assertEqual(_extract_toolset_names(result), [
            "EditorToolset.LogsToolset",
            "MetaHumanGenerator.MetaHumanToolset",
        ])

    def test_mcp_error_is_not_a_catalog(self):
        result = {
            "isError": True,
            "structuredContent": {"toolsets": ["MetaHumanGenerator.MetaHumanToolset"]},
        }
        self.assertEqual(_extract_toolset_names(result), [])
