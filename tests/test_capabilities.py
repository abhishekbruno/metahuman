from pathlib import Path
import tempfile
import unittest

from metahuman_mcp.capabilities import _inspect_ue_installation


class CoreDataDetectionTests(unittest.TestCase):
    def test_texture_model_can_be_nested(self):
        with tempfile.TemporaryDirectory() as directory:
            engine = Path(directory)
            optional = (
                engine / "Engine/Plugins/MetaHuman/MetaHumanCharacter/Content/Optional"
            )
            texture_model = optional / "TextureSynthesis" / "Models" / "model.ar"
            body_texture = optional / "BodyTextures" / "texture.uasset"
            for marker in (texture_model, body_texture):
                marker.parent.mkdir(parents=True)
                marker.touch()

            result = _inspect_ue_installation(engine)
            self.assertTrue(result["optional_creator_core_data"]["installed"])
