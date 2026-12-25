#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ChatPack 对话包生成器（Python 标准库，零依赖）。

把一份 ``chatpack.conversation.v1`` 的 JSON 渲染成 Agent 友好的对话包::

    <out>/<标题>_<YYYY-MM-DD>/
        conversation.md
        manifest.json
        artifacts/...

示例::

    python3 chatpack_pack.py --input input.json --out ./exports
    python3 chatpack_pack.py --input input.json --out ./exports \
        --artifact ./报告.docx --artifact ./截图/

时区默认东八区（UTC+8），可用环境变量 ``CHATPACK_TZ_OFFSET`` 覆盖，
例如 ``CHATPACK_TZ_OFFSET=+09:00`` 或 ``CHATPACK_TZ_OFFSET=+00:00``。

格式说明见仓库 ``docs/FORMAT.md``。
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, NoReturn

IN_SCHEMA = "chatpack.conversation.v1"
MANIFEST_SCHEMA = "chatpack.manifest.v1"
INVALID_FS = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')
DEFAULT_TZ_OFFSET = "+08:00"

# 脱敏规则：默认写入 conversation.md 前把敏感信息替换为占位符，避免交给其他 Agent
# 或传到 GitHub 时泄露。四类：密钥（[REDACTED]）、本地路径（[PATH]）、邮箱（[EMAIL]）、
# 手机号（[PHONE]）。顺序上先处理 KEY = "..." 赋值，再处理独立令牌；路径先于邮箱/手机号，
# 避免把路径里的数字或 @ 拆开；邮箱先于手机号，避免 `user138...@example.com` 被当成手机号。
_REDACTION_KEYS = ("secrets", "paths", "emails", "phones")
_PATH_TRIM = ".,;:!?)]}，。；：！？）】》”’"

_SECRET_ASSIGN_RE = re.compile(
    r'(?i)(\b[A-Z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD)\s*[:=]\s*)(["\']?)([^\s"\']{8,})\2'
)
_SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"), "[REDACTED]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"), "[REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "[REDACTED]"),
    (re.compile(r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}\b"), "[REDACTED]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"), "[REDACTED]"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"), "[REDACTED]"),
    (re.compile(r"(?<![A-Z0-9])AKIA[0-9A-Z]{16}(?![A-Z0-9])"), "[REDACTED]"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), "[REDACTED]"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"), "[REDACTED]"),
    (re.compile(r"\bhf_[A-Za-z0-9]{20,}\b"), "[REDACTED]"),
    (re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{16,}", re.I), "Bearer [REDACTED]"),
]
_WIN_PATH_RE = re.compile(r"(?<![A-Za-z0-9_])[A-Za-z]:[\\/][^\s\"'<>|]+")
_UNC_PATH_RE = re.compile(r"(?<![A-Za-z0-9_])\\\\[A-Za-z0-9._$-]+\\[^\s\"'<>|]+")
_UNIX_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_.:/-])/(?:home|Users|root|tmp|var|opt|mnt|private|etc|usr|srv|Volumes|workspace|data)"
    r"(?:/[^\s\"'<>|]+)+"
)
_HOME_PATH_RE = re.compile(r"(?<![A-Za-z0-9_.:/-])~[\\/][^\s\"'<>|]+")
_EMAIL_RE = re.compile(
    r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"
)
_PHONE_CN_RE = re.compile(
    r"(?<![0-9])(?:\+?86[-\s]?)?1[3-9][0-9](?:[-\s]?[0-9]{4}){2}(?![0-9])"
)
_PHONE_INTL_RE = re.compile(r"(?<![0-9])\+[1-9][-\s]?[0-9](?:[-\s]?[0-9]){6,13}(?![0-9])")


def _empty_redaction_counts() -> dict[str, int]:
    return {key: 0 for key in _REDACTION_KEYS}


def _merge_counts(total: dict[str, int], part: dict[str, int]) -> None:
    for key in _REDACTION_KEYS:
        total[key] += part[key]


def redact_text(text: str) -> tuple[str, dict[str, int]]:
    """把密钥、本地路径、邮箱、手机号替换为占位符，返回 (处理后文本, 各类次数)。"""
    counts = _empty_redaction_counts()
    if not text:
        return text, counts

    def _assign(match: re.Match[str]) -> str:
        counts["secrets"] += 1
        return f"{match.group(1)}{match.group(2)}[REDACTED]{match.group(2)}"

    text = _SECRET_ASSIGN_RE.sub(_assign, text)
    for pattern, replacement in _SECRET_PATTERNS:
        def _secret_repl(_match: re.Match[str], _replacement: str = replacement) -> str:
            counts["secrets"] += 1
            return _replacement

        text = pattern.sub(_secret_repl, text)

    def _path_repl(match: re.Match[str]) -> str:
        raw = match.group(0)
        stripped = raw.rstrip(_PATH_TRIM)
        tail = raw[len(stripped):]
        if not stripped:
            return raw
        counts["paths"] += 1
        return "[PATH]" + tail

    for pattern in (_WIN_PATH_RE, _UNC_PATH_RE, _UNIX_PATH_RE, _HOME_PATH_RE):
        text = pattern.sub(_path_repl, text)

    def _email_repl(_match: re.Match[str]) -> str:
        counts["emails"] += 1
        return "[EMAIL]"

    text = _EMAIL_RE.sub(_email_repl, text)

    def _phone_repl(_match: re.Match[str]) -> str:
        counts["phones"] += 1
        return "[PHONE]"

    text = _PHONE_CN_RE.sub(_phone_repl, text)
    text = _PHONE_INTL_RE.sub(_phone_repl, text)
    return text, counts


def redact_secrets(text: str) -> tuple[str, int]:
    """兼容旧接口：只返回密钥脱敏次数与处理后的文本。"""
    text, counts = redact_text(text)
    return text, counts["secrets"]


def _redact_value(value: Any) -> tuple[Any, dict[str, int]]:
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, list):
        total = _empty_redaction_counts()
        out = []
        for seg in value:
            if isinstance(seg, dict) and isinstance(seg.get("text"), str):
                seg = dict(seg)
                seg["text"], part = redact_text(seg["text"])
                _merge_counts(total, part)
            out.append(seg)
        return out, total
    return value, _empty_redaction_counts()


def redact_document(doc: dict) -> tuple[dict, dict[str, int]]:
    """返回脱敏后的文档副本与各类脱敏次数（不修改原 doc）。"""
    safe = copy.deepcopy(doc)
    total = _empty_redaction_counts()
    for turn in safe.get("turns") or []:
        for message in turn.get("messages") or []:
            if not isinstance(message, dict):
                continue
            key = "text" if message.get("text") is not None else "content"
            if key in message and message.get(key) is not None:
                message[key], part = _redact_value(message[key])
                _merge_counts(total, part)
    return safe, total


def local_tz() -> timezone:
    raw = os.environ.get("CHATPACK_TZ_OFFSET", "").strip() or DEFAULT_TZ_OFFSET
    match = re.fullmatch(r"([+-])(\d{2}):?(\d{2})", raw)
    if not match:
        return timezone(timedelta(hours=8))
    sign = 1 if match.group(1) == "+" else -1
    delta = timedelta(hours=int(match.group(2)), minutes=int(match.group(3)))
    return timezone(sign * delta)


def die(message: str) -> NoReturn:
    print(f"chatpack: 错误: {message}", file=sys.stderr)
    raise SystemExit(2)


def now_local() -> datetime:
    return datetime.now(local_tz())


def iso_now() -> str:
    return now_local().replace(microsecond=0).isoformat()


def fmt_time(value: Any) -> str:
    if not value:
        return ""
    text = str(value).strip()
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=local_tz())
    return dt.astimezone(local_tz()).strftime("%Y-%m-%d %H:%M")


def yq(value: Any) -> str:
    """YAML 安全字符串：JSON 双引号字符串即合法 YAML 标量。"""
    return json.dumps("" if value is None else str(value), ensure_ascii=False)


def safe_name(title: str) -> str:
    name = INVALID_FS.sub("_", (title or "").strip())
    name = re.sub(r"\s+", " ", name).strip(" ._")
    name = name[:60].rstrip(" ._")
    return name or "conversation"


def close_fence(text: str) -> str:
    """消息里有未闭合的代码围栏时在末尾补一个，避免吞掉后面的结构。"""
    fences = sum(1 for line in text.splitlines() if line.lstrip().startswith("```"))
    if fences % 2 == 1:
        return text.rstrip("\n") + "\n```"
    return text


def message_text(message: dict) -> str:
    text = message.get("text")
    if text is None:
        text = message.get("content")
    if isinstance(text, list):
        parts = []
        for seg in text:
            if isinstance(seg, str):
                parts.append(seg)
            elif isinstance(seg, dict) and seg.get("type") == "text":
                parts.append(str(seg.get("text") or ""))
            elif isinstance(seg, dict):
                parts.append(f"[{seg.get('type') or '内容'}]")
        text = "\n".join(p for p in parts if p)
    return close_fence("" if text is None else str(text))


def render_markdown(doc: dict, exported_at: str, artifacts: list[dict]) -> str:
    title = str(doc.get("title") or "").strip() or "未命名对话"
    source = str(doc.get("source") or "unknown")
    source_name = str(doc.get("source_name") or source)
    turns = doc.get("turns") or []
    total = sum(len(turn.get("messages") or []) for turn in turns)

    lines = ["---"]
    lines.append(f"title: {yq(title)}")
    lines.append(f"source: {yq(source)}")
    lines.append(f"source_name: {yq(source_name)}")
    lines.append(f"conversation_id: {yq(doc.get('conversation_id') or '')}")
    lines.append(f"created_at: {yq(doc.get('created_at') or '')}")
    lines.append(f"updated_at: {yq(doc.get('updated_at') or '')}")
    lines.append(f"exported_at: {yq(exported_at)}")
    lines.append(f"turns: {len(turns)}")
    lines.append(f"messages: {total}")
    lines.append("---")
    lines.append("")
    lines.append(f"# {title}")
    lines.append("")
    lines.append(f"- 来源：{source_name}")
    if doc.get("conversation_id"):
        lines.append(f"- 会话 ID：`{doc['conversation_id']}`")
    start = fmt_time(doc.get("created_at"))
    end = fmt_time(doc.get("updated_at"))
    if start and end and start != end:
        lines.append(f"- 时间：{start} — {end}")
    elif start:
        lines.append(f"- 时间：{start}")
    lines.append(f"- 轮数：{len(turns)} 轮 / {total} 条消息")
    lines.append("")

    for i, turn in enumerate(turns, 1):
        status = str(turn.get("status") or "completed")
        suffix = "" if status == "completed" else f"（{status}）"
        lines.append("---")
        lines.append("")
        # 展示编号按导出顺序 1..N 连续排列；源数据的 sequence 可能跳号（豆包常见），不直接当标题。
        lines.append(f"## 第 {i} 轮{suffix}")
        started = fmt_time(turn.get("started_at"))
        if started:
            lines.append("")
            lines.append(f"*{started}*")
        lines.append("")
        for message in turn.get("messages") or []:
            role = str(message.get("role") or "unknown")
            role_label = {"user": "用户", "assistant": "助手"}.get(role, role)
            when = fmt_time(message.get("created_at"))
            head = f"### {role_label}"
            if when:
                head += f" · {when}"
            lines.append(head)
            lines.append("")
            body = message_text(message)
            lines.append(body if body.strip() else "（空）")
            lines.append("")
            if message.get("truncated"):
                lines.append("> ⚠️ 该消息被服务端截断")
                lines.append("")

    if artifacts:
        lines.append("---")
        lines.append("")
        lines.append("## 产物")
        lines.append("")
        for art in artifacts:
            lines.append(f"- `{art['path']}`（{art['size_h']}）")
        lines.append("")

    return "\n".join(lines).rstrip("\n") + "\n"


def human_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 ** 2:
        return f"{n / 1024:.1f} KB"
    if n < 1024 ** 3:
        return f"{n / 1024 ** 2:.1f} MB"
    return f"{n / 1024 ** 3:.1f} GB"


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def expand_artifacts(specs: list[str]) -> list[Path]:
    files: list[Path] = []
    for spec in specs:
        path = Path(spec).expanduser()
        if not path.exists():
            die(f"产物不存在: {spec}")
        if path.is_dir():
            for child in sorted(path.rglob("*")):
                if not child.is_file():
                    continue
                rel_parts = child.relative_to(path).parts
                if any(p.startswith(".") or p == "__pycache__" for p in rel_parts):
                    continue
                files.append(child)
        else:
            files.append(path)
    return files


def _validate_doc(doc: Any) -> dict:
    if not isinstance(doc, dict):
        die("input.json 顶层必须是对象")
    if doc.get("schema") not in (None, "", IN_SCHEMA):
        die(f"schema 应为 {IN_SCHEMA}，收到: {doc.get('schema')}")
    if not isinstance(doc.get("turns"), list):
        die("input.json 缺少 turns 数组")
    return doc


def pack_document(
    doc: dict,
    out_dir: str | os.PathLike,
    *,
    artifact_specs: list[str] | None = None,
    force: bool = False,
    redact_secrets: bool = True,
) -> dict:
    """把一份 conversation 文档写成对话文件夹。

    返回 ``{"dir": Path, "manifest": dict}``。
    """
    doc = _validate_doc(doc)
    exported_at = iso_now()
    day = now_local().strftime("%Y-%m-%d")
    pkg_name = f"{safe_name(doc.get('title') or '')}_{day}"
    out_root = Path(out_dir).expanduser().resolve()
    pkg_dir = out_root / pkg_name

    if pkg_dir.exists():
        if force:
            shutil.rmtree(pkg_dir)
        else:
            die(f"目标目录已存在: {pkg_dir}（加 --force 覆盖）")
    out_root.mkdir(parents=True, exist_ok=True)
    pkg_dir.mkdir(parents=True, exist_ok=True)

    artifacts_meta: list[dict] = []
    art_dir = pkg_dir / "artifacts"
    for file_path in expand_artifacts(artifact_specs or []):
        art_dir.mkdir(parents=True, exist_ok=True)
        target = art_dir / file_path.name
        idx = 2
        while target.exists():
            target = art_dir / f"{file_path.stem}-{idx}{file_path.suffix}"
            idx += 1
        shutil.copy2(file_path, target)
        size = target.stat().st_size
        artifacts_meta.append({
            "path": f"artifacts/{target.name}",
            "name": target.name,
            "source": str(file_path),
            "size": size,
            "size_h": human_size(size),
            "sha256": sha256_of(target),
        })

    if redact_secrets:
        rendered_doc, redaction_counts = redact_document(doc)
    else:
        rendered_doc, redaction_counts = doc, _empty_redaction_counts()
    md = render_markdown(rendered_doc, exported_at, artifacts_meta)
    md_path = pkg_dir / "conversation.md"
    md_path.write_text(md, encoding="utf-8")

    files_meta = [{
        "path": "conversation.md",
        "size": md_path.stat().st_size,
        "sha256": sha256_of(md_path),
    }]
    for art in artifacts_meta:
        files_meta.append({"path": art["path"], "size": art["size"], "sha256": art["sha256"]})

    turns = doc.get("turns") or []
    manifest = {
        "schema": MANIFEST_SCHEMA,
        "generated_at": exported_at,
        "conversation": {
            "source": doc.get("source") or "unknown",
            "source_name": doc.get("source_name") or doc.get("source") or "Unknown",
            "conversation_id": doc.get("conversation_id") or "",
            "title": doc.get("title") or "",
            "created_at": doc.get("created_at") or "",
            "updated_at": doc.get("updated_at") or "",
        },
        "counts": {
            "turns": len(turns),
            "messages": sum(len(t.get("messages") or []) for t in turns),
            "artifacts": len(artifacts_meta),
        },
        "redactions": {
            "enabled": bool(redact_secrets),
            **redaction_counts,
        },
        "files": files_meta,
    }
    manifest_path = pkg_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {"dir": pkg_dir, "manifest": manifest}


def build(args: argparse.Namespace) -> int:
    src = Path(args.input).expanduser()
    if not src.is_file():
        die(f"找不到输入文件: {args.input}")
    try:
        doc = json.loads(src.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        die(f"input.json 不是合法 JSON: {exc}")
    result = pack_document(
        doc,
        args.out,
        artifact_specs=args.artifact or [],
        force=args.force,
        redact_secrets=not args.no_redact,
    )
    print(str(result["dir"]))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="把 chatpack.conversation.v1 JSON 渲染为 Markdown 对话包文件夹")
    parser.add_argument("--input", required=True, help="input.json 路径（chatpack.conversation.v1）")
    parser.add_argument("--out", required=True, help="输出根目录：包文件夹会写在这里")
    parser.add_argument("--artifact", action="append", default=[], metavar="PATH",
                        help="要一起打包的产物文件或目录，可重复传多次")
    parser.add_argument("--force", action="store_true", help="已存在同名目录时覆盖")
    parser.add_argument("--no-redact", action="store_true",
                        help="不脱敏，原样保留对话中的 API Key / Token、本地路径、邮箱、手机号等敏感信息")
    args = parser.parse_args(argv)
    return build(args)


if __name__ == "__main__":
    raise SystemExit(main())