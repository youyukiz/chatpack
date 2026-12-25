#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""core/chatpack_pack.py 的单元测试（标准库 unittest）。"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "core"))

import chatpack_pack as cp  # noqa: E402


def sample_doc() -> dict:
    return {
        "schema": "chatpack.conversation.v1",
        "source": "doubao",
        "source_name": "豆包",
        "conversation_id": "conv-demo",
        "title": "开题报告/讨论: 第1版?",
        "created_at": "2026-12-25T16:04:53+08:00",
        "updated_at": "2026-12-25T16:14:49+08:00",
        "turns": [
            {
                "sequence": 1,
                "status": "completed",
                "started_at": "2026-12-25T16:04:52+08:00",
                "messages": [
                    {"role": "user", "created_at": "2026-12-25T16:04:52+08:00", "text": "帮我写开题", "truncated": False},
                    {"role": "assistant", "created_at": "2026-12-25T16:04:54+08:00",
                     "text": "好的：\n```python\nprint(1)\n", "truncated": True},
                ],
            },
            {
                "sequence": 11,
                "status": "interrupted",
                "started_at": "2026-12-25T16:10:00+08:00",
                "messages": [
                    {"role": "user", "created_at": "2026-12-25T16:10:00+08:00", "text": "[图片]", "truncated": False},
                    {"role": "assistant", "created_at": "2026-12-25T16:10:02+08:00", "text": "", "truncated": False},
                ],
            },
        ],
    }


class ChatPackCoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.work = Path(self.tmp.name)
        self.out = self.work / "exports"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_pack_with_artifacts_outputs_folder_only(self) -> None:
        doc = sample_doc()
        report = self.work / "查新报告.docx"
        report.write_bytes(b"docx-bytes")
        shots = self.work / "截图"
        shots.mkdir()
        (shots / "a.png").write_bytes(b"png-a")
        (shots / "b.png").write_bytes(b"png-b")

        result = cp.pack_document(
            doc, self.out, artifact_specs=[str(report), str(shots)]
        )
        pkg_dir: Path = result["dir"]

        self.assertTrue(pkg_dir.is_dir())
        self.assertEqual(pkg_dir.name, "开题报告_讨论_ 第1版_2026-12-25")
        self.assertEqual(list(self.out.glob("*.zip")), [])
        self.assertNotIn("zip", result)

        md = (pkg_dir / "conversation.md").read_text(encoding="utf-8")
        self.assertIn('title: "开题报告/讨论: 第1版?"', md)
        self.assertIn('source: "doubao"', md)
        self.assertIn("## 第 1 轮\n", md)
        self.assertIn("## 第 2 轮（interrupted）", md)
        self.assertNotIn("第 11 轮", md)
        self.assertIn("> ⚠️ 该消息被服务端截断", md)
        self.assertIn("## 产物", md)
        self.assertIn("artifacts/查新报告.docx", md)
        self.assertIn("artifacts/a.png", md)
        # 未闭合的代码围栏被补齐
        self.assertIn("print(1)\n```", md)
        self.assertIn("（空）", md)

        art_dir = pkg_dir / "artifacts"
        self.assertEqual((art_dir / "查新报告.docx").read_bytes(), b"docx-bytes")
        self.assertEqual((art_dir / "a.png").read_bytes(), b"png-a")

        manifest = json.loads((pkg_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["schema"], "chatpack.manifest.v1")
        self.assertEqual(manifest["counts"], {"turns": 2, "messages": 4, "artifacts": 3})
        self.assertEqual(manifest["redactions"], {"enabled": True, "secrets": 0, "paths": 0, "emails": 0, "phones": 0})
        self.assertEqual(len(manifest["files"]), 4)
        md_sha = hashlib.sha256((pkg_dir / "conversation.md").read_bytes()).hexdigest()
        self.assertEqual(manifest["files"][0]["sha256"], md_sha)
        self.assertTrue(manifest["conversation"]["title"].startswith("开题报告/讨论"))

    def test_existing_target_requires_force(self) -> None:
        doc = sample_doc()
        first = cp.pack_document(doc, self.out)
        with self.assertRaises(SystemExit) as ctx:
            cp.pack_document(doc, self.out)
        self.assertEqual(ctx.exception.code, 2)
        second = cp.pack_document(doc, self.out, force=True)
        self.assertEqual(first["dir"], second["dir"])

    def test_duplicate_artifact_names_get_suffix(self) -> None:
        d1 = self.work / "d1"
        d2 = self.work / "d2"
        d1.mkdir()
        d2.mkdir()
        (d1 / "same.txt").write_text("one", encoding="utf-8")
        (d2 / "same.txt").write_text("two", encoding="utf-8")
        result = cp.pack_document(sample_doc(), self.out, artifact_specs=[str(d1 / "same.txt"), str(d2 / "same.txt")])
        art = result["dir"] / "artifacts"
        self.assertEqual((art / "same.txt").read_text(encoding="utf-8"), "one")
        self.assertEqual((art / "same-2.txt").read_text(encoding="utf-8"), "two")

    def test_secrets_are_redacted_by_default_and_can_be_disabled(self) -> None:
        doc = sample_doc()
        fake_key = "sk-test1234567890abcdefghijklmnop"
        doc["turns"][0]["messages"][0]["text"] = f"我的 key 是 {fake_key}，请帮我配置"
        doc["turns"][0]["messages"][1]["text"] = (
            f"已写入：OPENAI_API_KEY = \"{fake_key}\" 和 Bearer abcdefghijklmnopqrstuvwxyz"
        )

        result = cp.pack_document(doc, self.out)
        md = (result["dir"] / "conversation.md").read_text(encoding="utf-8")
        self.assertNotIn(fake_key, md)
        self.assertNotIn("abcdefghijklmnopqrstuvwxyz", md)
        self.assertIn("[REDACTED]", md)
        self.assertEqual(result["manifest"]["redactions"], {"enabled": True, "secrets": 3, "paths": 0, "emails": 0, "phones": 0})

        raw = cp.pack_document(doc, self.out, force=True, redact_secrets=False)
        raw_md = (raw["dir"] / "conversation.md").read_text(encoding="utf-8")
        self.assertIn(fake_key, raw_md)
        self.assertEqual(raw["manifest"]["redactions"], {"enabled": False, "secrets": 0, "paths": 0, "emails": 0, "phones": 0})

    def test_paths_emails_phones_are_redacted(self) -> None:
        doc = sample_doc()
        doc["turns"][0]["messages"][0]["text"] = (
            "文件在 D:/work/project/报告.docx，也有 /home/alice/notes.md 和 ~/secret.txt；"
            "共享 \\\\server\\share\\report.docx；"
            "联系 alice@example.com 或 13812345678、+1 415-555-2671；"
            "网址 https://example.com/home/page 保留"
        )
        result = cp.pack_document(doc, self.out)
        md = (result["dir"] / "conversation.md").read_text(encoding="utf-8")
        for raw in ("D:/work/project/报告.docx", "/home/alice/notes.md", "~/secret.txt", "\\\\server\\share\\report.docx", "alice@example.com", "13812345678", "+1 415-555-2671"):
            self.assertNotIn(raw, md)
        self.assertIn("[PATH]", md)
        self.assertIn("[EMAIL]", md)
        self.assertIn("[PHONE]", md)
        self.assertIn("https://example.com/home/page", md)
        self.assertEqual(result["manifest"]["redactions"], {"enabled": True, "secrets": 0, "paths": 4, "emails": 1, "phones": 2})

    def test_cli_stdout_is_absolute_folder(self) -> None:
        src = self.work / "input.json"
        src.write_text(json.dumps(sample_doc(), ensure_ascii=False), encoding="utf-8")
        code = cp.main(["--input", str(src), "--out", str(self.out)])
        self.assertEqual(code, 0)
        folders = [p for p in self.out.iterdir() if p.is_dir()]
        self.assertEqual(len(folders), 1)
        self.assertTrue(folders[0].resolve().is_dir())
        self.assertEqual(list(self.out.glob("*.zip")), [])

    def test_cli_rejects_bad_schema(self) -> None:
        src = self.work / "input.json"
        src.write_text(json.dumps({"schema": "other", "turns": []}), encoding="utf-8")
        with self.assertRaises(SystemExit):
            cp.main(["--input", str(src), "--out", str(self.out)])


if __name__ == "__main__":
    unittest.main()