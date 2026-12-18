# -*- coding: utf-8 -*-
"""
PyInstaller 自定义运行时钩子：在 PyQt5 运行时钩子之前预加载新版 MSVCP140.dll。

PyQt5 自带较旧的 MSVCP140.dll，QtCore 加载后再导入 onnxruntime 时会因
VC 运行库版本冲突导致进程崩溃。通过在 Qt 之前加载随包提供的新版
MSVCP140.dll，确保整个进程统一使用新版运行库。

作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import ctypes
import os
import sys

# 保持 DLL 句柄引用，避免运行库句柄被提前回收
_MSVCP_HANDLE = None


def _preload_msvcp() -> None:
    """
    按优先顺序加载 MSVCP140.dll。

    优先使用打包目录中的新版运行库，其次使用系统目录中的版本；
    加载失败时静默跳过，由后续逻辑自行报错。

    @author user-lwl
    @date 2026-12-17
    """
    global _MSVCP_HANDLE
    if sys.platform != "win32":
        return
    candidates: list[str] = []
    base = getattr(sys, "_MEIPASS", None)
    if base:
        candidates.append(os.path.join(base, "MSVCP140.dll"))
    system_root = os.environ.get("SystemRoot") or os.environ.get("WINDIR") or r"C:\Windows"
    candidates.append(os.path.join(system_root, "System32", "MSVCP140.dll"))
    for path in candidates:
        if not os.path.isfile(path):
            continue
        try:
            _MSVCP_HANDLE = ctypes.WinDLL(path)
            return
        except Exception:
            continue


_preload_msvcp()
