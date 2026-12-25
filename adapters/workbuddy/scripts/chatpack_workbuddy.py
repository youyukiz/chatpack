#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""WorkBuddy 对话导出器：把本机 WorkBuddy 会话打包成 ChatPack 对话包。

数据来源（均为本机只读文件，不联网、不改动 WorkBuddy 数据）：
  - ~/.workbuddy/workbuddy.db                 会话列表（标题 / 时间 / 工作目录）
  - ~/.workbuddy/projects/<项目>/<会话>.jsonl   对话正文（message 行）
  - ~/.workbuddy/artifact-index/<会话>.json    会话产物清单（file:// 路径）

示例：
  python chatpack_workbuddy.py --list
  python chatpack_workbuddy.py --session latest --out D:/exports
  python chatpack_workbuddy.py --match 文献阅读笔记 --out D:/exports

只依赖 Python 3 标准库；聊天正文解析部分可单独被测试导入。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse

# 允许直接以脚本方式运行：优先找同目录的 chatpack_pack.py（发布包），
# 再找仓库里的 core/chatpack_pack.py（源码布局）。
HERE = Path(__file__).resolve().parent
for _candidate in (HERE / "chatpack_pack.py", HERE.parents[2] / "core" / "chatpack_pack.py"):
    if _candidate.is_file():
        sys.path.insert(0, str(_candidate.parent))
        break
import chatpack_pack as cp  # noqa: E402

SOURCE = "workbuddy"
SOURCE_NAME = "WorkBuddy"

SYSTEM_REMINDER_RE = re.compile(r"<system-reminder\b[^>]*>.*?</system-reminder>", re.S | re.I)
USER_QUERY_RE = re.compile(r"<user_query\b[^>]*>(.*?)</user_query>", re.S | re.I)
CB_SUMMARY_RE = re.compile(r"<cb_summary\b[^>]*>.*?</cb_summary>", re.S | re.I)
IMAGE_PATH_RE = re.compile(r"<image_local_path\b[^>]*>.*?</image_local_path>", re.S | re.I)
IMAGE_PATH_TAG_RE = re.compile(r"<image_local_path\b[^>]*>(.*?)</image_local_path>", re.S | re.I)
IMAGE_BLOCK_TYPES = ("image_blob_ref", "image", "image_url", "input_image")


def wb_home() -> Path:
    raw = os.environ.get("WORKBUDDY_HOME", "").strip()
    if raw:
        return Path(raw).expanduser()
    return Path.home() / ".workbuddy"


def ms_to_iso(value) -> str:
    """把 WorkBuddy 的毫秒时间戳转成带时区的 ISO 字符串。"""
    if value in (None, ""):
        return ""
    try:
        ms = int(value)
    except (TypeError, ValueError):
        return str(value)
    tz = cp.local_tz()
    return datetime.fromtimestamp(ms / 1000, tz=tz).replace(microsecond=0).isoformat()


def clean_user_text(text: str, *, strip_image_tags: bool = False) -> str:
    """去掉 WorkBuddy 注入的 system-reminder 等包装，只留用户真正输入的内容。

    strip_image_tags=True 时删掉 <image_local_path> 标签（图片占位由 image 块统一生成，
    避免同一条消息里重复出现两次 `[图片]`）。
    """
    if not isinstance(text, str):
        return ""
    raw = text.strip()
    if not raw:
        return ""
    # 压缩摘要（上下文压缩时系统生成的“前情提要”）不是用户消息
    stripped = CB_SUMMARY_RE.sub("", raw).strip()
    if not stripped or raw.startswith("<cb_summary"):
        return ""
    stripped = SYSTEM_REMINDER_RE.sub("", stripped).strip()
    queries = [q.strip() for q in USER_QUERY_RE.findall(stripped) if q.strip()]
    if queries:
        body = "\n\n".join(queries)
    else:
        body = stripped
    body = IMAGE_PATH_RE.sub("" if strip_image_tags else "[图片]", body)
    body = body.strip()
    if not body:
        return ""
    # 只剩标签的注入消息（例如只有 current_time）不算用户发言
    if re.fullmatch(r"(?:<[^>]+>\s*)+", body):
        return ""
    return body


def image_source_from_block(block: dict) -> str | None:
    """从 WorkBuddy 图片块里找本机可读的图片路径。"""
    for key in ("blob_path", "local_path", "path", "file_path"):
        value = block.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    source = block.get("source")
    if isinstance(source, dict):
        for key in ("path", "file_path", "local_path"):
            value = source.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return None


def extract_user_content(blocks: list) -> tuple[str, list[str | None]]:
    """提取用户可见正文与按占位符顺序排列的图片路径。"""
    parts: list[str] = []
    images: list[str | None] = []
    has_image_block = any(
        isinstance(block, dict) and block.get("type") in IMAGE_BLOCK_TYPES
        for block in blocks
    )
    for block in blocks:
        if isinstance(block, str):
            cleaned = clean_user_text(block, strip_image_tags=has_image_block)
            if cleaned:
                parts.append(cleaned)
            continue
        if not isinstance(block, dict):
            continue
        btype = block.get("type")
        if btype in ("input_text", "text"):
            raw = block.get("text") or ""
            if not has_image_block and isinstance(raw, str):
                images.extend(p.strip() or None for p in IMAGE_PATH_TAG_RE.findall(raw))
            cleaned = clean_user_text(raw, strip_image_tags=has_image_block)
            if cleaned:
                parts.append(cleaned)
        elif btype in IMAGE_BLOCK_TYPES:
            images.append(image_source_from_block(block))
            parts.append("[图片]")
        elif btype in ("file", "document", "file_ref"):
            parts.append(f"[文件: {block.get('name') or '附件'}]")
        # 工具结果 / 其他内部块不进入可读对话
    # 合并相邻重复（同一用户消息可能因重试被拆成多块）；图片占位符与图片一一对应，不去重
    unique: list[str] = []
    for part in parts:
        if part != "[图片]" and unique and unique[-1] == part:
            continue
        unique.append(part)
    return "\n\n".join(unique).strip(), images


def extract_user_blocks(blocks: list) -> str:
    text, _ = extract_user_content(blocks)
    return text


def extract_assistant_blocks(blocks: list) -> str:
    parts: list[str] = []
    for block in blocks:
        if isinstance(block, str):
            parts.append(block)
            continue
        if not isinstance(block, dict):
            continue
        btype = block.get("type")
        if btype in ("output_text", "text"):
            text = block.get("text")
            if isinstance(text, str) and text.strip():
                parts.append(text)
        elif btype == "image":
            parts.append("[图片]")
        # reasoning / tool_use / tool_result 等不进入可读对话
    return "\n\n".join(parts).strip()


def parse_transcript(jsonl_path: Path) -> dict:
    """解析 WorkBuddy 会话 jsonl，返回 {ai_title, turns, created_at, updated_at, user_images}。"""
    turns: list[dict] = []
    user_images: list[dict] = []
    current: dict | None = None
    ai_title = ""
    first_ts = ""
    last_ts = ""
    seen_ids: set[str] = set()

    def ensure_turn(when: str) -> dict:
        nonlocal current
        if current is None:
            current = {"sequence": len(turns) + 1, "status": "completed",
                       "started_at": when, "messages": []}
            turns.append(current)
        return current

    with jsonl_path.open("r", encoding="utf-8") as fh:
        for line_no, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(obj, dict):
                continue
            etype = obj.get("type")
            ts = ms_to_iso(obj.get("timestamp"))
            if ts:
                first_ts = first_ts or ts
                last_ts = ts
            if etype == "ai-title":
                candidate = obj.get("aiTitle")
                if isinstance(candidate, str) and candidate.strip():
                    ai_title = candidate.strip()
                continue
            if etype != "message":
                continue
            role = obj.get("role")
            if role not in ("user", "assistant"):
                continue
            msg_id = obj.get("id")
            if isinstance(msg_id, str):
                if msg_id in seen_ids:
                    continue
                seen_ids.add(msg_id)
            content = obj.get("content")
            if isinstance(content, str):
                blocks = [{"type": "text", "text": content}]
            elif isinstance(content, list):
                blocks = content
            else:
                continue

            if role == "user":
                text, images = extract_user_content(blocks)
                if not text:
                    continue
                current = {"sequence": len(turns) + 1, "status": "completed",
                           "started_at": ts, "messages": []}
                turns.append(current)
                current["messages"].append({
                    "role": "user", "created_at": ts, "text": text, "truncated": False,
                })
                if any(images):
                    user_images.append({
                        "turn": len(turns) - 1,
                        "message": len(current["messages"]) - 1,
                        "images": images,
                    })
            else:
                text = extract_assistant_blocks(blocks)
                if not text:
                    continue
                turn = ensure_turn(ts)
                turn["messages"].append({
                    "role": "assistant", "created_at": ts, "text": text, "truncated": False,
                })

    for turn in turns:
        if not any(m["role"] == "user" for m in turn["messages"]):
            turn["status"] = "orphan"
    return {"ai_title": ai_title, "turns": turns, "created_at": first_ts,
            "updated_at": last_ts, "user_images": user_images}


def _connect_readonly(db_path: Path) -> sqlite3.Connection:
    """以只读方式打开正在被 WorkBuddy 使用的 SQLite；必要时先复制到临时目录。"""
    try:
        con = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True, timeout=2)
        con.row_factory = sqlite3.Row
        con.execute("select 1 from sessions limit 1")
        return con
    except sqlite3.Error:
        tmp = Path(tempfile.mkdtemp(prefix="chatpack-wb-"))
        for suffix in ("", "-wal", "-shm"):
            src = Path(str(db_path) + suffix)
            if src.exists():
                shutil.copy2(src, tmp / (db_path.name + suffix))
        con = sqlite3.connect(str(tmp / db_path.name))
        con.row_factory = sqlite3.Row
        return con


def load_sessions(home: Path) -> list[dict]:
    db = home / "workbuddy.db"
    if not db.is_file():
        return []
    con = _connect_readonly(db)
    try:
        columns = {row[1] for row in con.execute("pragma table_info(sessions)").fetchall()}
        if "id" not in columns:
            return []
        wanted = ["id", "cwd", "title", "custom_title", "status", "created_at", "updated_at", "deleted_at"]
        select = ", ".join(col if col in columns else f"null as {col}" for col in wanted)
        order = "updated_at" if "updated_at" in columns else "rowid"
        rows = con.execute(f"select {select} from sessions order by {order} desc").fetchall()
    except sqlite3.Error:
        return []
    finally:
        con.close()
    out = []
    for row in rows:
        if row["deleted_at"] not in (None, 0, ""):
            continue
        out.append({k: row[k] for k in row.keys()})
    return out


def normalize_cwd(value: str | None) -> str:
    if not value:
        return ""
    return os.path.normcase(os.path.abspath(value)).replace("/", os.sep)


def pick_session(sessions: list[dict], *, session_id: str | None, match: str | None, cwd: str | None) -> dict | None:
    if session_id and session_id not in ("latest", "current"):
        for row in sessions:
            if row["id"] == session_id:
                return row
        return None
    pool = sessions
    if cwd:
        want = normalize_cwd(cwd)
        same = [r for r in pool if normalize_cwd(r.get("cwd")) == want]
        if same:
            pool = same
    if match:
        lowered = match.lower()
        hits = [r for r in pool if lowered in ((r.get("custom_title") or r.get("title") or "").lower())]
        if hits:
            return hits[0]
        return None
    return pool[0] if pool else None


def find_transcript(home: Path, session_id: str) -> Path | None:
    root = home / "projects"
    if not root.is_dir():
        return None
    exact = [p for p in root.glob(f"*/{session_id}.jsonl") if p.is_file()]
    if exact:
        exact.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return exact[0]
    return None


def uri_to_path(uri: str) -> Path | None:
    if not isinstance(uri, str) or not uri:
        return None
    if uri.startswith("file://"):
        parsed = urlparse(uri)
        raw = unquote(parsed.path)
        if re.match(r"^/[A-Za-z]:/", raw):
            raw = raw[1:]
        return Path(raw)
    if os.path.isabs(uri):
        return Path(uri)
    return None


def find_artifacts(home: Path, session_id: str, extra: list[str] | None = None) -> tuple[list[Path], list[dict]]:
    """返回 (可打包的本地文件, 缺失/跳过的产物说明)。"""
    found: list[Path] = []
    skipped: list[dict] = []
    index = home / "artifact-index" / f"{session_id}.json"
    if index.is_file():
        try:
            data = json.loads(index.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            data = {}
        for art in data.get("artifacts") or []:
            if not isinstance(art, dict):
                continue
            path = uri_to_path(art.get("uri") or "")
            name = art.get("name") or (path.name if path else "artifact")
            if path is None:
                continue
            if path.is_file():
                if path not in found:
                    found.append(path)
            else:
                skipped.append({"name": name, "reason": "文件已移动或不存在"})
    for item in extra or []:
        path = Path(item).expanduser()
        if path.exists():
            if path not in found:
                found.append(path)
        else:
            skipped.append({"name": str(item), "reason": "文件不存在"})
    return found, skipped


def unique_artifact_name(name: str, used: set[str]) -> str:
    if name not in used:
        used.add(name)
        return name
    stem, ext = os.path.splitext(name)
    idx = 2
    while f"{stem}-{idx}{ext}" in used:
        idx += 1
    candidate = f"{stem}-{idx}{ext}"
    used.add(candidate)
    return candidate


def replace_image_placeholders(text: str, names: list[str | None]) -> str:
    """按顺序把 `[图片]` 占位符换成 `[图片: artifacts/xxx]`；没找回来的保持 `[图片]`。"""
    parts: list[str] = []
    pos = 0
    for idx, match in enumerate(re.finditer(re.escape("[图片]"), text)):
        parts.append(text[pos:match.start()])
        name = names[idx] if idx < len(names) else None
        parts.append(f"[图片: artifacts/{name}]" if name else "[图片]")
        pos = match.end()
    parts.append(text[pos:])
    return "".join(parts)


def stage_user_images(parsed: dict, doc: dict, artifact_files: list[Path]) -> Path | None:
    """把 WorkBuddy 用户截图复制到临时目录，并改写正文占位符；返回临时目录（无图时为 None）。"""
    groups = parsed.get("user_images") or []
    if not groups:
        return None
    used = {p.name for p in artifact_files}
    stage_dir: Path | None = None
    for group in groups:
        turn_idx = group.get("turn")
        msg_idx = group.get("message")
        images = group.get("images") or []
        if not isinstance(turn_idx, int) or not isinstance(msg_idx, int):
            continue
        try:
            message = doc["turns"][turn_idx]["messages"][msg_idx]
        except (IndexError, KeyError, TypeError):
            continue
        names: list[str | None] = []
        for k, raw_path in enumerate(images, 1):
            if not raw_path:
                names.append(None)
                continue
            src = Path(raw_path).expanduser()
            if not src.is_file():
                names.append(None)
                continue
            ext = src.suffix.lower() or ".png"
            final_name = unique_artifact_name(f"第{turn_idx + 1}轮_截图{k}{ext}", used)
            if stage_dir is None:
                stage_dir = Path(tempfile.mkdtemp(prefix="chatpack-wb-img-"))
            target = stage_dir / final_name
            shutil.copy2(src, target)
            artifact_files.append(target)
            names.append(final_name)
        if any(names):
            message["text"] = replace_image_placeholders(str(message.get("text") or ""), names)
    return stage_dir


def build_doc(session: dict, parsed: dict, transcript_path: Path) -> dict:
    title = (session.get("custom_title") or session.get("title") or parsed.get("ai_title")
             or f"WorkBuddy 会话 {session['id'][:8]}").strip()
    created = ms_to_iso(session.get("created_at")) or parsed.get("created_at") or ""
    updated = ms_to_iso(session.get("updated_at")) or parsed.get("updated_at") or ""
    return {
        "schema": cp.IN_SCHEMA,
        "source": SOURCE,
        "source_name": SOURCE_NAME,
        "conversation_id": session["id"],
        "title": title,
        "created_at": created,
        "updated_at": updated,
        "turns": parsed["turns"],
    }


def list_sessions(home: Path, sessions: list[dict], limit: int = 20) -> None:
    print(f"WorkBuddy 会话（最多显示 {limit} 条，按最近更新排序）：")
    for idx, row in enumerate(sessions[:limit], 1):
        title = row.get("custom_title") or row.get("title") or "（无标题）"
        when = ms_to_iso(row.get("updated_at"))[:16].replace("T", " ")
        transcript = "有记录" if find_transcript(home, row["id"]) else "无本地记录"
        print(f"{idx:>2}. [{when}] {title}  |  {row['id']}  |  {transcript}  |  {row.get('cwd') or ''}")


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

    parser = argparse.ArgumentParser(description="把 WorkBuddy 本机会话导出为 ChatPack 对话包")
    parser.add_argument("--list", action="store_true", help="列出最近会话后退出")
    parser.add_argument("--limit", type=int, default=20, help="--list 显示条数")
    parser.add_argument("--session", default="latest", help="会话 ID，或 latest / current（默认 latest）")
    parser.add_argument("--match", help="按标题关键词挑选会话")
    parser.add_argument("--cwd", help="优先选该工作目录下最近更新的会话")
    parser.add_argument("--out", help="输出目录（默认 <会话工作目录>/chatpack_exports 或当前目录）")
    parser.add_argument("--artifact", action="append", default=[], help="额外要打包的产物路径，可重复")
    parser.add_argument("--no-artifacts", action="store_true", help="不自动收集会话产物")
    parser.add_argument("--force", action="store_true", help="覆盖已存在的同名包")
    parser.add_argument("--no-redact", action="store_true",
                        help="不脱敏，原样保留对话中的 API Key / Token 等敏感信息（默认会脱敏）")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出结果，便于 Agent 解析")
    parser.add_argument("--home", help="覆盖 ~/.workbuddy 目录（调试用）")
    args = parser.parse_args(argv)

    home = Path(args.home).expanduser() if args.home else wb_home()
    sessions = load_sessions(home)
    if not sessions:
        print(f"chatpack: 在 {home} 下没有找到 WorkBuddy 会话数据库（workbuddy.db）", file=sys.stderr)
        return 2

    if args.list:
        list_sessions(home, sessions, args.limit)
        return 0

    session = pick_session(sessions, session_id=args.session, match=args.match, cwd=args.cwd or os.getcwd())
    if session is None:
        print("chatpack: 没有找到匹配的会话；用 --list 查看全部会话，再用 --session <ID> 指定。", file=sys.stderr)
        return 2

    transcript = find_transcript(home, session["id"])
    if transcript is None:
        print(f"chatpack: 找到会话「{session.get('custom_title') or session.get('title') or session['id']}」，"
              f"但没有本地聊天记录文件（projects/*/{session['id']}.jsonl）。"
              "请先在 WorkBuddy 客户端打开一次该会话，或换一个会话。", file=sys.stderr)
        return 2

    parsed = parse_transcript(transcript)
    if not parsed["turns"]:
        print("chatpack: 会话记录里没有可导出的用户/助手消息。", file=sys.stderr)
        return 2

    if args.out:
        out_dir = Path(args.out).expanduser()
    else:
        fallback = session.get("cwd") or os.getcwd()
        out_dir = Path(fallback).expanduser() / "chatpack_exports"

    artifact_files: list[Path] = []
    skipped: list[dict] = []
    if not args.no_artifacts:
        artifact_files, skipped = find_artifacts(home, session["id"], args.artifact)
    elif args.artifact:
        for item in args.artifact:
            p = Path(item).expanduser()
            if p.exists():
                artifact_files.append(p)

    doc = build_doc(session, parsed, transcript)
    stage_dir: Path | None = None
    try:
        stage_dir = stage_user_images(parsed, doc, artifact_files)
        result = cp.pack_document(
            doc,
            out_dir,
            artifact_specs=[str(p) for p in artifact_files],
            force=args.force,
            redact_secrets=not args.no_redact,
        )
    except SystemExit as exc:
        return int(exc.code or 2)
    finally:
        if stage_dir is not None:
            shutil.rmtree(stage_dir, ignore_errors=True)

    summary = {
        "ok": True,
        "session_id": session["id"],
        "title": doc["title"],
        "turns": result["manifest"]["counts"]["turns"],
        "messages": result["manifest"]["counts"]["messages"],
        "artifacts": result["manifest"]["counts"]["artifacts"],
        "redactions": result["manifest"].get("redactions", {
            "enabled": not args.no_redact, "secrets": 0, "paths": 0, "emails": 0, "phones": 0,
        }),
        "skipped_artifacts": skipped,
        "dir": str(result["dir"]),
        "source": SOURCE,
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print(f"已导出：{doc['title']}")
        print(f"  轮数/消息：{summary['turns']} 轮 / {summary['messages']} 条")
        print(f"  产物：{summary['artifacts']} 个" + (f"（{len(skipped)} 个未能打包）" if skipped else ""))
        redactions = summary["redactions"]
        redacted_total = sum(
            v for k, v in redactions.items() if k != "enabled" and isinstance(v, int)
        )
        if redactions.get("enabled") and redacted_total:
            parts = []
            labels = (("secrets", "密钥"), ("paths", "路径"), ("emails", "邮箱"), ("phones", "手机号"))
            for key, label in labels:
                if isinstance(redactions.get(key), int) and redactions[key] > 0:
                    parts.append(f"{label} {redactions[key]}")
            detail = f"（{'，'.join(parts)}）" if parts else ""
            print(f"  已脱敏：{redacted_total} 处敏感信息{detail}")
        print(f"  文件夹：{result['dir']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())