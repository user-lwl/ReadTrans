# -*- coding: utf-8 -*-
"""
同时打包 ReadTrans 的两个版本。

变体说明：
1. clean 版：dist/ReadTrans.exe，不包含 resources/builtin_articles.json，
   不含任何文章原文与参考译文，可用于公开分发；
2. personal 版：dist/ReadTrans-personal.exe，包含本地
   resources/builtin_articles.json，仅供个人本地使用，请勿对外分发。

两个版本分别使用独立的 PyInstaller 工作目录（build/clean 与 build/personal），
避免构建缓存互相污染。

作者：user-lwl
日期：2026-12-18
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC_FILE = ROOT / "ReadTrans.spec"
BUILTIN_FILE = ROOT / "resources" / "builtin_articles.json"
DIST_DIR = ROOT / "dist"
BUILD_DIR = ROOT / "build"


def build_variant(variant: str) -> Path:
    """
    调用 PyInstaller 构建指定变体。

    @param variant 打包变体：clean（无内置文章）或 personal（包含内置文章）
    @return 生成的 exe 路径
    @raises RuntimeError PyInstaller 构建失败时抛出
    @author user-lwl
    @date 2026-12-18
    """
    output_name = "ReadTrans-personal" if variant == "personal" else "ReadTrans"
    output_path = DIST_DIR / f"{output_name}.exe"
    if output_path.exists():
        output_path.unlink()
    env = os.environ.copy()
    env["READTRANS_BUILD_VARIANT"] = variant
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--distpath",
        str(DIST_DIR),
        "--workpath",
        str(BUILD_DIR / variant),
        str(SPEC_FILE),
    ]
    print(f"[ReadTrans] 开始构建 {variant} 版本（产物：{output_path}）", flush=True)
    result = subprocess.run(command, cwd=str(ROOT), env=env)
    if result.returncode != 0:
        raise RuntimeError(f"{variant} 版本打包失败，退出码 {result.returncode}")
    if not output_path.is_file():
        raise RuntimeError(f"{variant} 版本打包完成但未找到产物：{output_path}")
    return output_path


def main() -> int:
    """
    依次构建 clean 与 personal 两个版本并输出产物信息。

    @return 进程退出码（0 成功，1 失败）
    @author user-lwl
    @date 2026-12-18
    """
    if not BUILTIN_FILE.is_file():
        print(f"[ReadTrans] 未找到本地文章库文件：{BUILTIN_FILE}", flush=True)
        print("[ReadTrans] 请先在本地准备该文件，再执行双版本打包。", flush=True)
        return 1
    try:
        clean_path = build_variant("clean")
        print(f"[ReadTrans] clean 版完成：{clean_path}（{clean_path.stat().st_size / 1024 / 1024:.1f} MB）", flush=True)
        personal_path = build_variant("personal")
        print(f"[ReadTrans] personal 版完成：{personal_path}（{personal_path.stat().st_size / 1024 / 1024:.1f} MB）", flush=True)
    except RuntimeError as exc:
        print(f"[ReadTrans] 打包失败：{exc}", file=sys.stderr, flush=True)
        return 1
    print("[ReadTrans] 双版本打包完成：ReadTrans.exe 用于公开分发，ReadTrans-personal.exe 仅供个人本地使用。", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
