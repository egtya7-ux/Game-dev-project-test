"""OpenAIGamesDesigner skill integration into the core subagent builder."""
import json
import sys
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from agents.subagents import build_subagents

class TestExternalGameDevSubagents(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config=json.loads((ROOT/"config.json").read_text(encoding="utf-8"))
        cls.agents={a.name:a for a in build_subagents(cls.config)}

    def test_external_game_roles_are_registered(self):
        self.assertTrue({"game_design_lead","game_audio_designer","game_animation_technical_artist","gameplay_qa_engineer","asset_catalog_researcher"}.issubset(self.agents))

    def test_game_design_role_receives_skills(self):
        agent=self.agents["game_design_lead"]
        self.assertIsNotNone(agent.skills_config)
        paths=list(agent.skills_config.override_config.skills_paths)
        self.assertTrue(any(p.endswith("game-design") for p in paths))
        self.assertTrue(all(Path(p).is_dir() for p in paths))

    def test_audio_and_animation_roles_receive_skill_packs(self):
        for name, expected in [("game_audio_designer","game-audio-design"),("game_animation_technical_artist","game-animation-pipeline")]:
            with self.subTest(name=name):
                agent=self.agents[name]
                self.assertIsNotNone(agent.skills_config)
                self.assertTrue(any(p.endswith(expected) for p in agent.skills_config.override_config.skills_paths))

    def test_qa_role_receives_validation_skill(self):
        agent=self.agents["gameplay_qa_engineer"]
        self.assertTrue(any(p.endswith("game-prototype-validation") for p in agent.skills_config.override_config.skills_paths))

    def test_assetfurnace_observer_receives_only_read_only_inspection_tools(self):
        agent = self.agents["assetfurnace_observer"]
        tool_names = {tool.__name__ for tool in agent.tools}
        self.assertEqual(
            tool_names,
            {
                "assetfurnace_status",
                "assetfurnace_list_engines",
                "assetfurnace_list_assets",
                "assetfurnace_list_versions",
            },
        )

    def test_engine_and_procedural_roles_receive_specialized_skills(self):
        checks = {
            "procedural_world_designer": "procedural-gen",
            "unity_engine_integrator": "unity-build-pipeline",
            "godot_engine_integrator": "godot-gdscript-headless-testing",
            "unreal_engine_integrator": "unreal-packaging",
        }
        for name, expected in checks.items():
            with self.subTest(name=name):
                agent = self.agents[name]
                paths = agent.skills_config.override_config.skills_paths
                self.assertTrue(any(path.endswith(expected) for path in paths))
                self.assertTrue(all(Path(path).is_dir() for path in paths))

if __name__=="__main__": unittest.main()

