import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[1] / "abenext_merchant/support/voice_workspace.py"

class WorkspaceTest(unittest.TestCase):
    def test_definition(self):
        with patch.dict(sys.modules, {"frappe": types.ModuleType("frappe")}):
            spec = importlib.util.spec_from_file_location("voice_workspace_test", PATH)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            definition = module.workspace_definition()
        self.assertEqual(definition["label"], "Abenext Call Center")
        self.assertEqual(definition["roles"], [{"role": "System Manager"}])
        self.assertEqual(definition["public"], 1)
        blocks = json.loads(definition["content"])
        labels = [b["data"]["shortcut_name"] for b in blocks if b["type"] == "shortcut"]
        self.assertEqual(labels, [s["label"] for s in definition["shortcuts"]])
        self.assertEqual(len(labels), len(set(labels)))
        self.assertEqual(len(labels), 10)
        self.assertIn("Abenext Call Center Settings", [s.get("link_to") for s in definition["shortcuts"]])
