#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跨平台「选择文件夹」弹窗：选中的目录路径打印到 stdout，取消则 exit 1。

仅用 Python 标准库 tkinter；无图形环境（如远程 SSH）时会失败退出，
调用方应准备好默认输出目录。
"""
from __future__ import annotations

import sys


def main() -> int:
    try:
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        selected = filedialog.askdirectory(title="选择对话包的保存位置", mustexist=False)
        root.destroy()
        if not selected:
            return 1
        print(selected)
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"pick_folder: 无法打开文件夹选择框: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())