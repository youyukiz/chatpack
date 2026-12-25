#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""WorkBuddy 适配器单元测试（构造一个假的 ~/.workbuddy 目录）。"""
from __future__ import annotations

import contextlib
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "core"))
sys.path.insert(0, str(ROOT / "adapters" / "workbuddy" / "scripts"))

import chatpack_workbuddy as wb  # noqa: E402


class WorkBuddyAdapterTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.home = self.base / "wbhome"
        self.home.mkdir()
        self.session_id = "11111111-2222-3333-4444-555555555555"
        ws = self.base / "ws"
        ws.mkdir()
        self.ws = ws

        db = self.home / "workbuddy.db"
        con = sqlite3.connect(db)
        con.execute(
            "create table sessions (id text primary key, cwd text, title text, custom_title text, "
            "status text, created_at integer, updated_at integer, deleted_at text)"
        )
        con.execute(
            "insert into sessions values (?,?,?,?,?,?,?,?)",
            (self.session_id, str(ws), "旧标题", "文献阅读笔记", "completed",
             1796107770579, 1796108000000, None),
        )
        con.commit()
        con.close()

        proj = self.home / "projects" / "d-ws"
        proj.mkdir(parents=True)
        lines = [
            {"type": "session-meta", "sessionId": self.session_id, "timestamp": "1796107769000"},
            {"type": "message", "id": "m1", "timestamp": "1796107770000", "role": "user",
             "content": [{"type": "input_text", "text":
                          '<system-reminder data-role="user-context">\n<user_info>OS: win32</user_info>\n</system-reminder>\n'
                          '<user_query>帮我总结这篇论文的研究方法和主要结论</user_query>'}]},
            {"type": "message", "id": "m2", "timestamp": "1796107780000", "role": "assistant",
             "content": [{"type": "output_text", "text": "论文采用了对照实验，主要结论有三点。"}]},
            {"type": "message", "id": "m3", "timestamp": "1796107790000", "role": "user",
             "content": [{"type": "input_text", "text": "<cb_summary>\nSummary of the conversation so far:\n</cb_summary>"}]},
            {"type": "message", "id": "m4", "timestamp": "1796107800000", "role": "user",
             "content": [{"type": "input_text", "text":
                          '<system-reminder data-role="additional-data">\n<current_time>x</current_time>\n</system-reminder>'},
                         {"type": "image_blob_ref", "blob": "..."},
                         {"type": "input_text", "text": "<user_query>再结合这张图说明一下</user_query>"}]},
            {"type": "message", "id": "m5", "timestamp": "1796107810000", "role": "assistant",
             "content": [{"type": "output_text", "text": "图中展示的是实验流程图。"}]},
            {"type": "message", "id": "m6", "timestamp": "1796107820000", "role": "assistant",
             "content": [{"type": "reasoning", "text": "internal thinking only"}]},
            {"type": "ai-title", "aiTitle": "AI 摘要标题", "timestamp": "1796107830000"},
        ]
        (proj / f"{self.session_id}.jsonl").write_text(
            "\n".join(json.dumps(x, ensure_ascii=False) for x in lines), encoding="utf-8"
        )

        produced = self.base / "文献笔记.docx"
        produced.write_bytes(b"docx")
        idx = self.home / "artifact-index"
        idx.mkdir()
        (idx / f"{self.session_id}.json").write_text(json.dumps({
            "artifacts": [
                {"name": "文献笔记.docx", "uri": produced.as_uri()},
                {"name": "丢失.pdf", "uri": (self.base / "nope.pdf").as_uri()},
            ]
        }, ensure_ascii=False), encoding="utf-8")
        self.produced = produced

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_parse_transcript(self) -> None:
        parsed = wb.parse_transcript(self.home / "projects" / "d-ws" / f"{self.session_id}.jsonl")
        self.assertEqual(parsed["ai_title"], "AI 摘要标题")
        self.assertEqual(len(parsed["turns"]), 2)
        first = parsed["turns"][0]["messages"]
        self.assertEqual([m["role"] for m in first], ["user", "assistant"])
        self.assertEqual(first[0]["text"], "帮我总结这篇论文的研究方法和主要结论")
        second = parsed["turns"][1]["messages"]
        self.assertEqual(len(second), 2)
        self.assertIn("[图片]", second[0]["text"])
        self.assertIn("再结合这张图说明一下", second[0]["text"])
        self.assertEqual(second[1]["text"], "图中展示的是实验流程图。")

    def test_cli_export(self) -> None:
        out = self.base / "exports"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = wb.main([
                "--home", str(self.home), "--session", "latest", "--cwd", str(self.ws),
                "--out", str(out), "--json",
            ])
        self.assertEqual(code, 0)
        summary = json.loads(buf.getvalue())
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["title"], "文献阅读笔记")
        self.assertEqual(summary["turns"], 2)
        self.assertEqual(summary["messages"], 4)
        self.assertEqual(summary["artifacts"], 1)
        self.assertEqual(len(summary["skipped_artifacts"]), 1)
        self.assertNotIn("zip", summary)
        pkg_dir = Path(summary["dir"])
        self.assertTrue(pkg_dir.is_dir())
        self.assertEqual(list(out.glob("*.zip")), [])
        md = (pkg_dir / "conversation.md").read_text(encoding="utf-8")
        self.assertIn("# 文献阅读笔记", md)
        self.assertNotIn("system-reminder", md)
        self.assertNotIn("Summary of the conversation", md)
        self.assertNotIn("internal thinking only", md)
        self.assertIn("`artifacts/文献笔记.docx`", md)
        self.assertEqual((Path(summary["dir"]) / "artifacts" / "文献笔记.docx").read_bytes(), b"docx")

    def test_cli_export_keeps_user_screenshot(self) -> None:
        home = self.base / "wbhome-img"
        (home / "projects" / "d-ws").mkdir(parents=True)
        session_id = "22222222-3333-4444-5555-666666666666"
        con = sqlite3.connect(home / "workbuddy.db")
        con.execute(
            "create table sessions (id text primary key, cwd text, title text, custom_title text, "
            "status text, created_at integer, updated_at integer, deleted_at text)"
        )
        con.execute(
            "insert into sessions values (?,?,?,?,?,?,?,?)",
            (session_id, str(self.ws), "带截图", None, "completed",
             1796107770579, 1796108000000, None),
        )
        con.commit()
        con.close()
        blob = self.base / "workbuddy-shot.png"
        blob.write_bytes(b"\x89PNG\r\n\x1a\nfake-image-bytes")
        lines = [
            {"type": "message", "id": "u1", "timestamp": 1796107770000, "role": "user",
             "content": [
                 {"type": "image_blob_ref", "blob_path": str(blob), "mime": "image/png"},
                 {"type": "input_text", "text": f"<image_local_path>{blob}</image_local_path>"},
                 {"type": "input_text", "text": "<user_query>帮我看这张截图</user_query>"},
             ]},
            {"type": "message", "id": "a1", "timestamp": 1796107780000, "role": "assistant",
             "content": [{"type": "output_text", "text": "看到了。"}]},
        ]
        (home / "projects" / "d-ws" / f"{session_id}.jsonl").write_text(
            "\n".join(json.dumps(x, ensure_ascii=False) for x in lines), encoding="utf-8"
        )
        out = self.base / "exports-img"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = wb.main([
                "--home", str(home), "--session", "latest", "--cwd", str(self.ws),
                "--out", str(out), "--json",
            ])
        self.assertEqual(code, 0)
        summary = json.loads(buf.getvalue())
        self.assertEqual(summary["artifacts"], 1)
        md = (Path(summary["dir"]) / "conversation.md").read_text(encoding="utf-8")
        self.assertIn("[图片: artifacts/第1轮_截图1.png]", md)
        self.assertEqual(
            (Path(summary["dir"]) / "artifacts" / "第1轮_截图1.png").read_bytes(),
            blob.read_bytes(),
        )
        self.assertEqual(list(out.glob("*.zip")), [])

    def test_list_and_match(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = wb.main(["--home", str(self.home), "--list"])
        self.assertEqual(code, 0)
        self.assertIn("文献阅读笔记", buf.getvalue())
        out = self.base / "exports2"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = wb.main(["--home", str(self.home), "--match", "文献", "--out", str(out), "--no-artifacts", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(buf.getvalue())["artifacts"], 0)


if __name__ == "__main__":
    unittest.main()