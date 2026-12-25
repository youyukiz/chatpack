#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""尽量找回豆包本地会话里用户上传的截图，并把它们接到 input.json 的 [图片] 占位符上。

背景：`im_get_conversation_messages` 对用户上传的图片只返回 entity JSON（没有 URL），
但豆包桌面端本地会话的 Agent 轨迹（`trajectory.jsonl`）里通常保留了当时 `Read`
工具读取 `ClipboardTemp/*.png` 的路径；这些文件可能还在本机。

脚本做三件事：
  1. 解析 input.json 里带 `[图片]` / `[图片] ×N` 的用户消息；
  2. 在本地会话目录 `...\\.sessions/<conversation_id>/agents/*/system/trajectory.jsonl`
     里按出现顺序找出 `Read` 过的 ClipboardTemp 图片（文件不在时尝试轨迹里的 image_link_list URL）；
  3. 按顺序把图片复制到 staging 目录并改名为「第N轮_截图K.png」，同时把 input.json
     的占位符改写成 `[图片: artifacts/第N轮_截图K.png]`，最后打印 JSON 摘要。

只读会话轨迹与 ClipboardTemp，不改豆包数据；找不到会话目录/轨迹/图片时安静跳过，返回 0。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import urllib.request
from pathlib import Path

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
PLACEHOLDER_RE = re.compile(r"\[图片\](?:\s*[×x]\s*(\d+))?")
READ_TOOLS = {"read", "read_file"}


def default_session_dir(conversation_id: str) -> Path | None:
    candidates: list[Path] = []
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(
            Path(local) / "Doubao" / "User Data" / "Default" / ".doubao"
            / "agent_mode" / "workspace" / ".sessions" / conversation_id
        )
    candidates.append(
        Path.home() / ".doubao" / "agent_mode" / "workspace" / ".sessions" / conversation_id
    )
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return None


def count_placeholders(text: str) -> int:
    total = 0
    for match in PLACEHOLDER_RE.finditer(text or ""):
        raw = match.group(1)
        total += int(raw) if raw else 1
    return total


def _read_entries(path: Path) -> list[dict]:
    entries: list[dict] = []
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(obj, dict):
                    entries.append(obj)
    except OSError:
        return []
    return entries


def _extract_tool_urls(entries: list[dict]) -> dict[str, str]:
    urls: dict[str, str] = {}
    for entry in entries:
        if entry.get("role") != "tool":
            continue
        call_id = entry.get("tool_call_id")
        links = entry.get("image_link_list")
        if call_id and isinstance(links, list) and links and isinstance(links[0], str):
            urls[str(call_id)] = links[0]
    return urls


def extract_image_batches(trajectory_path: Path) -> list[list[dict]]:
    """返回若干批图片（每批对应用户的一次上传/一轮消息），元素为 {path, url}。"""
    entries = _read_entries(trajectory_path)
    urls = _extract_tool_urls(entries)
    batches: list[list[dict]] = []
    current: list[dict] = []
    seen: set[str] = set()

    def flush() -> None:
        nonlocal current, seen
        if current:
            batches.append(current)
        current = []
        seen = set()

    for entry in entries:
        role = entry.get("role")
        if role == "user":
            flush()
            continue
        if role != "assistant":
            continue
        for call in entry.get("tool_calls") or []:
            if not isinstance(call, dict):
                continue
            fn = call.get("function") if isinstance(call.get("function"), dict) else {}
            name = str(fn.get("name") or call.get("name") or "").lower()
            if name not in READ_TOOLS:
                continue
            args = fn.get("arguments") if "arguments" in fn else call.get("arguments")
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    continue
            if not isinstance(args, dict):
                continue
            file_path = args.get("file_path") or args.get("path")
            if not isinstance(file_path, str) or not file_path:
                continue
            if Path(file_path).suffix.lower() not in IMAGE_EXTS:
                continue
            # 只认用户剪贴板临时图或确实存在的图片，避免把普通文件读入当截图
            if "ClipboardTemp" not in file_path and not Path(file_path).is_file():
                continue
            if file_path in seen:
                continue
            seen.add(file_path)
            current.append({
                "path": file_path,
                "url": urls.get(str(call.get("id") or ""), ""),
            })
    flush()
    return batches


def find_placeholder_groups(doc: dict) -> list[dict]:
    groups: list[dict] = []
    for turn_idx, turn in enumerate(doc.get("turns") or []):
        for msg_idx, message in enumerate(turn.get("messages") or []):
            if not isinstance(message, dict) or message.get("role") != "user":
                continue
            text = message.get("text")
            if not isinstance(text, str):
                continue
            count = count_placeholders(text)
            if count:
                groups.append({
                    "turn_idx": turn_idx,
                    "msg_idx": msg_idx,
                    "count": count,
                    "text": text,
                })
    return groups


def map_images(batches: list[list[dict]], groups: list[dict]) -> tuple[list[list[dict]], list[list[dict]]]:
    """尽量把图片批次映射到占位符组；返回 (mapped_groups, extra_images)。"""
    mapped: list[list[dict]] = [[] for _ in groups]
    if not batches or not groups:
        return mapped, [img for batch in batches for img in batch]
    if len(batches) == len(groups) and all(len(b) == g["count"] for b, g in zip(batches, groups)):
        return [list(b) for b in batches], []
    flat = [img for batch in batches for img in batch]
    cursor = 0
    for i, group in enumerate(groups):
        take = min(group["count"], max(0, len(flat) - cursor))
        mapped[i] = flat[cursor:cursor + take]
        cursor += take
    return mapped, flat[cursor:]


def _fetch_image(img: dict, target: Path) -> bool:
    src = Path(img.get("path") or "")
    if src.is_file():
        shutil.copy2(src, target)
        return True
    url = img.get("url") or ""
    if not url:
        return False
    try:
        with urllib.request.urlopen(url, timeout=20) as resp, target.open("wb") as out:
            shutil.copyfileobj(resp, out)
        return target.is_file() and target.stat().st_size > 0
    except Exception:  # noqa: BLE001
        try:
            target.unlink()
        except OSError:
            pass
        return False


def replace_placeholders(text: str, names: list[str]) -> str:
    """把占位符替换成 `[图片: artifacts/xxx.png]`；`[图片] ×2` 展开成两个链接。"""
    if not names:
        return text
    rendered = " ".join(f"[图片: artifacts/{name}]" for name in names)
    if len(PLACEHOLDER_RE.findall(text)) <= 1:
        return PLACEHOLDER_RE.sub(rendered, text, count=1)
    it = iter(names)

    def _sub(match: re.Match[str]) -> str:
        raw = match.group(1)
        n = int(raw) if raw else 1
        chunk = [next(it, "") for _ in range(n)]
        if not all(chunk):
            return match.group(0)
        return " ".join(f"[图片: artifacts/{name}]" for name in chunk)

    return PLACEHOLDER_RE.sub(_sub, text)


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

    parser = argparse.ArgumentParser(description="找回豆包本地会话里的用户截图并接入 input.json")
    parser.add_argument("--input", required=True, help="chatpack.conversation.v1 input.json")
    parser.add_argument("--conversation-id", help="默认取 input.json 里的 conversation_id")
    parser.add_argument("--session-dir", help="豆包本地 .sessions/<id> 目录（默认自动定位）")
    parser.add_argument("--staging", help="截图暂存目录（默认 input.json 同级的 chatpack_images/）")
    args = parser.parse_args(argv)

    input_path = Path(args.input).expanduser().resolve()
    if not input_path.is_file():
        print(f"collect_doubao_images: 找不到 input.json: {input_path}", file=sys.stderr)
        return 2
    try:
        doc = json.loads(input_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"collect_doubao_images: input.json 解析失败: {exc}", file=sys.stderr)
        return 2

    conversation_id = str(args.conversation_id or doc.get("conversation_id") or "").strip()
    session_dir = Path(args.session_dir).expanduser() if args.session_dir else (
        default_session_dir(conversation_id) if conversation_id else None
    )
    staging = Path(args.staging).expanduser() if args.staging else input_path.parent / "chatpack_images"

    groups = find_placeholder_groups(doc)
    summary: dict = {
        "ok": True,
        "conversation_id": conversation_id,
        "session_dir": str(session_dir) if session_dir else "",
        "placeholders": sum(g["count"] for g in groups),
        "found": 0,
        "mapped": 0,
        "artifacts": [],
        "missing": 0,
        "updated_input": str(input_path),
    }
    if not groups:
        print(json.dumps(summary, ensure_ascii=False))
        return 0
    if not session_dir or not session_dir.is_dir():
        summary["missing"] = summary["placeholders"]
        summary["reason"] = "找不到本地会话目录"
        print(json.dumps(summary, ensure_ascii=False))
        return 0

    trajectories = sorted(session_dir.glob("agents/*/system/trajectory.jsonl"))
    if not trajectories:
        summary["missing"] = summary["placeholders"]
        summary["reason"] = "找不到 trajectory.jsonl"
        print(json.dumps(summary, ensure_ascii=False))
        return 0

    batches: list[list[dict]] = []
    for trajectory in trajectories:
        batches.extend(extract_image_batches(trajectory))
    summary["found"] = sum(len(b) for b in batches)
    if not batches:
        summary["missing"] = summary["placeholders"]
        summary["reason"] = "本地轨迹里没有 Read 过的用户截图"
        print(json.dumps(summary, ensure_ascii=False))
        return 0

    mapped, extra = map_images(batches, groups)
    staging.mkdir(parents=True, exist_ok=True)
    artifacts: list[str] = []
    updated = False
    for group, images in zip(groups, mapped):
        if not images:
            continue
        turn = doc["turns"][group["turn_idx"]]
        message = turn["messages"][group["msg_idx"]]
        turn_no = group["turn_idx"] + 1
        names: list[str] = []
        for k, img in enumerate(images, 1):
            ext = Path(img.get("path") or "").suffix.lower()
            if ext not in IMAGE_EXTS:
                ext = ".png"
            filename = f"第{turn_no}轮_截图{k}{ext}"
            target = staging / filename
            if _fetch_image(img, target):
                artifacts.append(str(target))
                names.append(filename)
        if names:
            message["text"] = replace_placeholders(str(message.get("text") or ""), names)
            summary["mapped"] += len(names)
            updated = True

    summary["artifacts"] = artifacts
    summary["missing"] = max(0, summary["placeholders"] - summary["mapped"])
    if extra:
        summary["extra_images"] = len(extra)
    if updated:
        input_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())