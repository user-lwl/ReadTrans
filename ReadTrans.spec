# -*- mode: python ; coding: utf-8 -*-
"""
ReadTrans PyInstaller 打包配置（单文件 exe）。

说明：
1. 离线词典与离线翻译模型通过 resources 目录随包提供；
2. 通过环境变量 READTRANS_BUILD_VARIANT 控制打包变体：
   - clean（默认）：不包含 resources/builtin_articles.json，产物 dist/ReadTrans.exe，
     可用于公开分发；
   - personal：包含本地 resources/builtin_articles.json，产物
     dist/ReadTrans-personal.exe，仅供个人本地使用，不要对外分发；
3. onnxruntime 以数据目录方式随包释放（不参与 Analysis，避免打包机
   PyQt5 与 onnxruntime 导入顺序冲突），运行时由 app 内 preload_runtime 导入；
4. 通过自定义运行时钩子 tools/rthook_preload_msvcp.py 在 Qt 之前加载新版
   MSVCP140.dll，避免 PyQt5 自带的旧版运行库导致 onnxruntime 崩溃。

作者：user-lwl
日期：2026-12-17
"""

import os

from PyInstaller.utils.hooks import collect_all, collect_submodules, get_package_paths

_spec_dir = SPECPATH
_build_variant = os.environ.get("READTRANS_BUILD_VARIANT", "clean").strip().lower()
if _build_variant not in ("clean", "personal", "with-builtin", "builtin"):
    raise SystemExit(f"不支持的 READTRANS_BUILD_VARIANT 值：{_build_variant}（可选 clean / personal）")
_include_builtin = _build_variant in ("personal", "with-builtin", "builtin")
_exe_name = "ReadTrans-personal" if _include_builtin else "ReadTrans"
# get_package_paths 返回 (包所在父目录, 包目录本身)，这里取包目录本身
_ort_dir = get_package_paths("onnxruntime")[1]
_system_root = os.environ.get("SystemRoot") or r"C:\Windows"
_msvcp140 = os.path.join(_system_root, "System32", "MSVCP140.dll")
_tokenizers_data, _tokenizers_binaries, _tokenizers_hidden = collect_all("tokenizers")

datas = [
    (os.path.join(_spec_dir, "resources", "dict.db"), "resources"),
    (os.path.join(_spec_dir, "resources", "icon.ico"), "resources"),
    (os.path.join(_spec_dir, "resources", "arrow_up.svg"), "resources"),
    (os.path.join(_spec_dir, "resources", "arrow_down.svg"), "resources"),
    (os.path.join(_spec_dir, "resources", "translate"), os.path.join("resources", "translate")),
    (os.path.join(_spec_dir, "THIRD_PARTY_NOTICES.md"), "resources"),
    # 随包附带第三方组件完整许可文本，便于按 GPL/LGPL/BSD/MIT/Apache 等许可要求分发
    (os.path.join(_spec_dir, "licenses"), os.path.join("resources", "licenses")),
    (_ort_dir, "onnxruntime"),
    *_tokenizers_data,
]
# 个人版打包时打入本地文章库；默认 clean 版不包含任何文章或参考译文内容
_builtin_articles = os.path.join(_spec_dir, "resources", "builtin_articles.json")
if _include_builtin:
    if not os.path.isfile(_builtin_articles):
        raise SystemExit("personal 打包需要先准备 resources/builtin_articles.json")
    datas.insert(0, (_builtin_articles, "resources"))
binaries = [(_msvcp140, "."), *_tokenizers_binaries]
hiddenimports = [
    "PyQt5.QtSvg",
    "PyQt5.sip",
    "tokenizers",
    "tokenizers.tokenizers",
    "numpy",
    *collect_submodules("docx"),
    *_tokenizers_hidden,
]

a = Analysis(
    [os.path.join(_spec_dir, "main.py")],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[os.path.join(_spec_dir, "tools", "rthook_preload_msvcp.py")],
    excludes=[
        "onnxruntime",
        "tkinter",
        "PyQt6",
        "PySide6",
        "PySide2",
        "matplotlib",
        "PIL",
        "pytest",
        "cv2",
        # 排除 AGPL 许可的 PyMuPDF：PDF 解析仅使用 BSD-3-Clause 许可的 pypdf
        "pymupdf",
        "fitz",
        "pymupdf.layout",
        "pymupdf_layout",
        "pymupdf4llm",
        "pandas",
        "scipy",
        "yaml",
        "psutil",
        "IPython",
        "onnx",
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=_exe_name,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version=os.path.join(_spec_dir, "build_version_info.txt"),
    icon=[os.path.join(_spec_dir, "resources", "icon.ico")],
)
