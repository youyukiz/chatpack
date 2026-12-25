#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""仓库级检查：内核副本同步、插件清单完整性。"""
from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class RepoTest(unittest.TestCase):
    def test_core_copies_are_in_sync(self) -> None:
        core = ROOT / "core" / "chatpack_pack.py"
        for rel in (
            "adapters/doubao/skills/chat-export/scripts/chatpack_pack.py",
            "adapters/workbuddy/scripts/chatpack_pack.py",
        ):
            with self.subTest(rel=rel):
                self.assertEqual(sha(ROOT / rel), sha(core), f"{rel} 与 core 不一致，运行 python3 scripts/sync_core.py")

    def test_doubao_manifest(self) -> None:
        plugin = json.loads((ROOT / "adapters" / "doubao" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(plugin["name"], "chatpack")
        self.assertTrue((ROOT / "adapters" / "doubao" / "com.doubao" / "assets" / "icon.png").is_file())
        skill = ROOT / "adapters" / "doubao" / "skills" / "chat-export" / "SKILL.md"
        text = skill.read_text(encoding="utf-8")
        self.assertIn("name: chat-export", text)
        self.assertIn("chatpack_pack.py", text)

    def test_dsh_package_tables(self) -> None:
        pkg = json.loads((ROOT / "adapters" / "dsh" / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(pkg["exports"]["."], "./host.js")
        self.assertEqual(pkg["exports"]["./client"], "./client.js")
        self.assertEqual(pkg["dsh"]["bundle"]["patch"], "./cordis.patch.yml")
        self.assertIn("@deepseek-ai/dsh-client-ui-slots", pkg["dsh"]["client"]["inject"])
        for rel in ("host.js", "client.js", "cordis.patch.yml", "lib/chatpack.js", "lib/extract.js", "lib/markdown.js"):
            self.assertTrue((ROOT / "adapters" / "dsh" / rel).is_file(), rel)

    def test_workbuddy_skill_frontmatter(self) -> None:
        text = (ROOT / "adapters" / "workbuddy" / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"))
        head = text.split("---", 2)[1]
        self.assertIn("name: chatpack-export", head)
        self.assertIn("description:", head)
        self.assertIn("chatpack_workbuddy.py", text)


if __name__ == "__main__":
    unittest.main()