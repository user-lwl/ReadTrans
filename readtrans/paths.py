# -*- coding: utf-8 -*-
"""
应用路径与常量定义。

统一管理打包资源路径与用户数据目录，兼容源码运行与 PyInstaller 单文件运行。
作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from . import __app_name__, __version__

APP_NAME = __app_name__
APP_VERSION = __version__

# 内置只读资源文件名
BUILTIN_ARTICLES_RESOURCE = "builtin_articles.json"
DICT_RESOURCE = "dict.db"
ICON_RESOURCE = "icon.ico"
NOTICES_RESOURCE = "THIRD_PARTY_NOTICES.md"
LICENSES_DIR = "licenses"


def resource_path(relative: str) -> Path:
    """
    获取随程序打包的只读资源路径。

    PyInstaller 单文件运行时资源会被解压到 sys._MEIPASS；
    源码运行时资源位于项目根目录的 resources 目录。

    @param relative resources 目录下的相对路径
    @return 资源的绝对路径
    @author user-lwl
    @date 2026-12-17
    """
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "resources" / relative
    # 源码运行时 readtrans/paths.py 的上一级即为项目根目录
    return Path(__file__).resolve().parent.parent / "resources" / relative


def notices_path() -> Path:
    """
    获取第三方许可声明文件路径。

    源码运行时位于项目根目录；PyInstaller 单文件运行时位于解压后的 resources 目录。

    @return 第三方许可声明文件绝对路径
    @author user-lwl
    @date 2026-12-18
    """
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "resources" / NOTICES_RESOURCE
    return Path(__file__).resolve().parent.parent / NOTICES_RESOURCE


def licenses_dir() -> Path:
    """
    获取第三方组件的完整许可文本目录。

    源码运行时位于项目根目录的 licenses 目录；
    PyInstaller 单文件运行时位于解压后的 resources/licenses 目录。

    @return 第三方许可文本目录绝对路径
    @author user-lwl
    @date 2026-12-18
    """
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "resources" / LICENSES_DIR
    return Path(__file__).resolve().parent.parent / LICENSES_DIR


def user_data_dir() -> Path:
    """
    获取用户数据目录（文章库、生词本、设置与翻译缓存）。

    可通过环境变量 READTRANS_DATA_DIR 覆盖，便于测试与便携使用。

    @return 用户数据目录路径（不保证已存在）
    @author user-lwl
    @date 2026-12-17
    """
    override = os.environ.get("READTRANS_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / APP_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / APP_NAME


def ensure_user_data_dir() -> Path:
    """
    确保用户数据目录存在并返回该目录。

    @return 用户数据目录路径
    @author user-lwl
    @date 2026-12-17
    """
    path = user_data_dir()
    path.mkdir(parents=True, exist_ok=True)
    return path
