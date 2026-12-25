#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 core/chatpack_pack.py 同步到自带 Python 内核的适配器目录。

单源维护：内核只改 core/chatpack_pack.py，改完运行本脚本：

    python3 scripts/sync_core.py
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "core" / "chatpack_pack.py"
TARGETS = [
    ROOT / "adapters" / "doubao" / "skills" / "chat-export" / "scripts" / "chatpack_pack.py",
    ROOT / "adapters" / "workbuddy" / "scripts" / "chatpack_pack.py",
]


def main() -> int:
    if not CORE.is_file():
        print(f"找不到内核: {CORE}", file=sys.stderr)
        return 2
    for target in TARGETS:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(CORE, target)
        print(f"已同步 -> {target.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())