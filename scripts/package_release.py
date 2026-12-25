#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成三家适配器的发布 zip（dist/ 已被 .gitignore 忽略）。

    python3 scripts/package_release.py

产物：
    dist/chatpack-doubao.zip      豆包插件包（根目录直接是 plugin.json）
    dist/chatpack-workbuddy.zip   WorkBuddy 技能包（根目录直接是 SKILL.md）
    dist/dsh-chatpack.zip         DSH 插件包（解压后 dsh plugin add <目录>）
"""
from __future__ import annotations

import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"

PACKAGES = [
    ("chatpack-doubao.zip", ROOT / "adapters" / "doubao",
     ("tests", "__pycache__", ".DS_Store", "README.md", ".dbx", "project.json", ".gitignore")),
    ("chatpack-workbuddy.zip", ROOT / "adapters" / "workbuddy",
     ("tests", "__pycache__", ".DS_Store", "README.md")),
    ("dsh-chatpack.zip", ROOT / "adapters" / "dsh",
     ("tests", "node_modules", "__pycache__", ".DS_Store")),
]


def should_skip(rel: Path, skip_names: tuple[str, ...]) -> bool:
    parts = rel.parts
    if any(p in skip_names or p == "__pycache__" for p in parts):
        return True
    return rel.suffix in (".pyc", ".pyo")


def build_one(zip_name: str, src_dir: Path, skip_names: tuple[str, ...]) -> Path:
    DIST.mkdir(parents=True, exist_ok=True)
    out = DIST / zip_name
    if out.exists():
        out.unlink()
    count = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(src_dir.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(src_dir)
            if should_skip(rel, skip_names):
                continue
            zf.write(path, str(rel).replace("\\", "/"))
            count += 1
    print(f"{out.relative_to(ROOT)}  ({count} 个文件, {out.stat().st_size} 字节)")
    return out


def main() -> int:
    if (ROOT / "dist").exists():
        shutil.rmtree(DIST)
    for zip_name, src_dir, skip_names in PACKAGES:
        if not src_dir.is_dir():
            print(f"找不到适配器目录: {src_dir}", file=sys.stderr)
            return 2
        build_one(zip_name, src_dir, skip_names)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())