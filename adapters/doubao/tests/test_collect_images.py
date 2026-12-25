#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""collect_doubao_images.py 的离线单测。"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "chat-export" / "scripts" / "collect_doubao_images.py"


def _make_doc(conversation_id: str) -> dict:
    return {
        "schema": "chatpack.conversation.v1",
        "conversation_id": conversation_id,
        "title": "截图测试",
        "source": "doubao",
        "exported_at": "2026-12-25T00:00:00+08:00",
        "turns": [
            {"sequence": 1, "messages": [{"role": "user", "text": "你好"}]},
            {"sequence": 6, "messages": [{"role": "user", "text": "[图片] ×2"}]},
            {"sequence": 12, "messages": [{"role": "user", "text": "[图片]"}]},
        ],
    }


class CollectDoubaoImagesTest(unittest.TestCase):
    def test_maps_clipboard_images_to_placeholders(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            clipboard = root / "ClipboardTemp"
            clipboard.mkdir()
            img_a = clipboard / "a.png"
            img_b = clipboard / "b.png"
            img_c = clipboard / "c.png"
            img_a.write_bytes(b"png-a")
            img_b.write_bytes(b"png-b")
            img_c.write_bytes(b"png-c")

            session = root / "sessions" / "conv1"
            traj = session / "agents" / "agent1" / "system" / "trajectory.jsonl"
            traj.parent.mkdir(parents=True)
            lines = [
                {"role": "user", "content": "\n\n看看这两张图"},
                {"role": "assistant", "tool_calls": [
                    {"id": "call1", "type": "function", "function": {
                        "name": "Read", "arguments": {"file_path": str(img_a)}}},
                    {"id": "call2", "type": "function", "function": {
                        "name": "Read", "arguments": {"file_path": str(img_b)}}},
                ]},
                {"role": "tool", "tool_call_id": "call1", "content": "Read media file"},
                {"role": "tool", "tool_call_id": "call2", "content": "Read media file"},
                {"role": "user", "content": "\n\n再看这一张"},
                {"role": "assistant", "tool_calls": [
                    {"id": "call3", "type": "function", "function": {
                        "name": "Read", "arguments": json.dumps({"file_path": str(img_c)})}},
                ]},
                {"role": "tool", "tool_call_id": "call3", "content": "Read media file"},
            ]
            traj.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines), encoding="utf-8")

            input_path = root / "input.json"
            input_path.write_text(json.dumps(_make_doc("conv1"), ensure_ascii=False), encoding="utf-8")
            out = subprocess.check_output(
                [sys.executable, str(SCRIPT), "--input", str(input_path), "--session-dir", str(session)],
                text=True,
                encoding="utf-8",
            )
            summary = json.loads(out.strip().splitlines()[-1])
            self.assertTrue(summary["ok"])
            self.assertEqual(summary["found"], 3)
            self.assertEqual(summary["mapped"], 3)
            self.assertEqual(summary["missing"], 0)
            self.assertEqual(len(summary["artifacts"]), 3)

            doc = json.loads(input_path.read_text(encoding="utf-8"))
            self.assertEqual(doc["turns"][0]["messages"][0]["text"], "你好")
            self.assertEqual(
                doc["turns"][1]["messages"][0]["text"],
                "[图片: artifacts/第2轮_截图1.png] [图片: artifacts/第2轮_截图2.png]",
            )
            self.assertEqual(
                doc["turns"][2]["messages"][0]["text"],
                "[图片: artifacts/第3轮_截图1.png]",
            )
            names = sorted(p.name for p in (root / "chatpack_images").iterdir())
            self.assertEqual(names, ["第2轮_截图1.png", "第2轮_截图2.png", "第3轮_截图1.png"])

    def test_no_trajectory_keeps_input_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            input_path = root / "input.json"
            doc = _make_doc("conv2")
            input_path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
            session = root / "missing-session"
            out = subprocess.check_output(
                [sys.executable, str(SCRIPT), "--input", str(input_path), "--session-dir", str(session)],
                text=True,
                encoding="utf-8",
            )
            summary = json.loads(out.strip().splitlines()[-1])
            self.assertEqual(summary["mapped"], 0)
            self.assertEqual(summary["missing"], 3)
            doc_after = json.loads(input_path.read_text(encoding="utf-8"))
            self.assertEqual(doc_after, doc)


if __name__ == "__main__":
    unittest.main()