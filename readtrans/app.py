# -*- coding: utf-8 -*-
"""
应用启动与命令行入口。

负责高 DPI 适配、全局样式初始化、数据加载、主窗口创建，以及用于打包成品
验证的命令行自检参数。

作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import json
import os
import sys
import argparse
from pathlib import Path
from typing import Any

from . import __app_name__, __version__
from .offline_translator import preload_runtime
from .paths import ICON_RESOURCE, licenses_dir, notices_path, resource_path

# 在导入 PyQt5/Qt 之前预先加载 onnxruntime 等推理依赖，避免本机环境下 DLL 冲突导致崩溃
preload_runtime()


def _configure_high_dpi() -> None:
    """
    在创建 QApplication 之前配置高 DPI 缩放策略。

    启用高 DPI 缩放与位图缩放，并采用 PassThrough 舍入策略，使 125%/150% 等
    非整数缩放下字体与布局更贴近系统设置。

    @author user-lwl
    @date 2026-12-17
    """
    from PyQt5.QtCore import Qt
    from PyQt5.QtGui import QGuiApplication
    from PyQt5.QtWidgets import QApplication

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    try:
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    except Exception:
        pass


def _create_application(argv: list[str]) -> Any:
    """
    创建并配置 QApplication（Fusion 风格、字体检测与全局样式表）。

    @param argv 命令行参数
    @return QApplication 实例
    @author user-lwl
    @date 2026-12-17
    """
    from PyQt5.QtCore import Qt
    from PyQt5.QtGui import QIcon
    from PyQt5.QtWidgets import QApplication

    from .ui import icons, theme

    app = QApplication.instance()
    if app is None:
        _configure_high_dpi()
        app = QApplication(argv)
    app.setApplicationName(__app_name__)
    app.setApplicationDisplayName(__app_name__)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(__app_name__)
    try:
        app.setStyle("Fusion")
    except Exception:
        pass
    theme.detect_fonts(app)
    app.setFont(theme.ui_font(10))
    app.setStyleSheet(theme.build_stylesheet())
    icon_path = resource_path(ICON_RESOURCE)
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))
    else:
        app.setWindowIcon(icons.brand_icon())
    return app


def _apply_dark_titlebar_hint(window: Any) -> None:
    """
    尝试设置浅色标题栏（Windows 10 1809+ / Windows 11）。

    仅作视觉优化，失败时静默忽略，不影响功能。

    @param window 主窗口
    @author user-lwl
    @date 2026-12-17
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes

        hwnd = int(window.winId())
        value = ctypes.c_int(1)
        # DWMWA_USE_IMMERSIVE_DARK_MODE = 20，置 0 表示使用浅色标题栏
        value = ctypes.c_int(0)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:
        pass


def _build_minimal_pdf(lines: list[str]) -> bytes:
    """
    生成仅含英文文本的最小 PDF 字节，用于自检与测试，不依赖第三方 PDF 写入库。

    @param lines 文本行列表（仅支持 ASCII 英文）
    @return PDF 文件字节
    @author user-lwl
    @date 2026-12-18
    """
    escaped = [line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for line in lines]
    content = "BT\n/F1 11 Tf\n" + "\n".join(f"1 0 0 1 72 {720 - i * 24} Tm ({text}) Tj" for i, text in enumerate(escaped)) + "\nET\n"
    content_bytes = content.encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(content_bytes)).encode("ascii") + b" >>\nstream\n" + content_bytes + b"endstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for index, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{index} 0 obj\n".encode("ascii") + obj + b"\nendobj\n"
    xref_pos = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode("ascii")
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode("ascii")
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    return bytes(out)


def run_self_test(window: Any, data: Any, report_path: str | None, screenshot_path: str | None) -> int:
    """
    对主窗口执行一次快速自检，可选导出截图与 JSON 报告。

    用于验证 PyInstaller 打包后的成品能否正常加载资源、词典、可选文章库与界面。

    @param window MainWindow 实例
    @param data AppData 实例
    @param report_path 自检报告 JSON 输出路径，可为 None
    @param screenshot_path 窗口截图 PNG 输出路径，可为 None
    @return 进程退出码（0 成功，1 失败）
    @author user-lwl
    @date 2026-12-17
    """
    from PyQt5.QtWidgets import QApplication

    from .ui.main_window import TAB_FULL, TAB_STUDY

    checks: dict[str, Any] = {}
    ok = True
    try:
        builtin = data.library.builtin_articles
        checks["builtin_articles"] = len(builtin)

        # 启动时不自动打开文章，展示空状态引导
        checks["startup_no_article"] = bool(window.current_article is None and window.article_empty.isVisible())
        ok = ok and checks["startup_no_article"]

        # 目录树顶层分组（内置文章 / 我的文章）应带有图标，年份节点展示为“YYYY年研考”
        checks["tree_icons"] = [
            bool(window._builtin_root is not None and not window._builtin_root.icon(0).isNull()),
            bool(window._my_root is not None and not window._my_root.icon(0).isNull()),
        ]
        root_title = window._builtin_root.text(0) if window._builtin_root is not None else ""
        first_year = window._builtin_root.child(0).text(0) if window._builtin_root is not None and window._builtin_root.childCount() > 0 else ""
        checks["tree_labels"] = [root_title, first_year]
        ok = ok and all(checks["tree_icons"]) and root_title.startswith("内置文章")
        if builtin:
            ok = ok and first_year.endswith("年研考")

        # 加载第一篇内置文章（本地未提供可选文章库时跳过）
        if builtin:
            window._load_article(builtin[0].id)
            QApplication.processEvents()
            checks["loaded_article"] = window.current_article.title if window.current_article else ""
            ok = ok and window.current_article is not None

        # 离线词典查询
        result = window.dictionary.lookup_local("abandon")
        checks["dict_abandon"] = bool(result and result.brief_meaning)
        ok = ok and checks["dict_abandon"]

        # 离线翻译自检：模型文件齐全、本地推理输出中文（独立于用户当前的翻译方式设置）
        from .offline_translator import OFFLINE_MODEL_DIR, OfflineTranslator

        model_dir = resource_path(OFFLINE_MODEL_DIR)
        checks["translate_model_dir"] = str(model_dir)
        offline_engine = OfflineTranslator(model_dir)
        checks["translate_missing_files"] = offline_engine.missing_files()
        ok = ok and not checks["translate_missing_files"]
        offline_text = offline_engine.translate("Reading makes people wise.")
        offline_engine.close()
        checks["offline_translation"] = offline_text
        checks["offline_translation_provider"] = "离线翻译"
        checks["translation_mode"] = getattr(window.translator, "mode", "")
        has_chinese = any("\u4e00" <= ch <= "\u9fff" for ch in offline_text)
        checks["offline_translation_ok"] = bool(offline_text.strip()) and has_chinese
        ok = ok and checks["offline_translation_ok"]

        # 渲染与划词、参考译文
        checks["theme_arrow_assets"] = [
            resource_path("arrow_up.svg").is_file(),
            resource_path("arrow_down.svg").is_file(),
        ]
        ok = ok and all(checks["theme_arrow_assets"])
        checks["third_party_notices"] = notices_path().is_file()
        # 随包附带的第三方完整许可文本目录应存在且包含 .txt 许可文件
        checks["third_party_licenses"] = licenses_dir().is_dir() and any(licenses_dir().glob("*.txt"))
        ok = ok and checks["third_party_notices"] and checks["third_party_licenses"]
        checks["fonts"] = {
            "ui": __import__("readtrans.ui.theme", fromlist=["UI_FONT"]).UI_FONT,
            "article": __import__("readtrans.ui.theme", fromlist=["ARTICLE_FONT"]).ARTICLE_FONT,
        }
        if window.current_article is not None:
            first_sentence = window.current_article.sentences[0].text if window.current_article.sentences else ""
            checks["first_sentence"] = first_sentence[:80]
            window._handle_selection("word", "abandon")
            QApplication.processEvents()
            checks["dict_word"] = window.dict_word.text()
            checks["dict_panel_visible"] = bool(window.dict_word.text())
            ok = ok and checks["dict_panel_visible"]
            window._handle_selection("sentence", first_sentence)
            QApplication.processEvents()
            checks["selection_translation"] = bool(window.sentence_trans.text().strip())
            ok = ok and checks["selection_translation"]
            if window.current_article.has_reference_translation:
                window._start_full_translation()
                QApplication.processEvents()
                checks["full_translation_ready"] = bool(window.full_browser.toPlainText().strip())
                ok = ok and checks["full_translation_ready"]
                # 等待文章标题译文生成并验证标题与译文都出现在全文页
                import time

                deadline = time.monotonic() + 20.0
                while time.monotonic() < deadline and window.full_title_zh is None:
                    QApplication.processEvents()
                    time.sleep(0.03)
                title_zh = window.full_title_zh or ""
                full_text = window.full_browser.toPlainText()
                first_para_en = window.current_article.paragraphs[0].en if window.current_article.paragraphs else ""
                checks["full_title_translation"] = title_zh
                checks["full_title_visible"] = bool(title_zh and title_zh in full_text)
                # 全文译文页只展示中文，不再重复显示英文标题与英文原文
                checks["full_english_hidden"] = bool(
                    (not title_zh or window.current_article.display_title() not in full_text)
                    and (not first_para_en or first_para_en[:30] not in full_text)
                )
                checks["full_paragraph_linking"] = bool(window._full_block_to_para) and bool(window._full_para_to_block)
                ok = ok and checks["full_title_visible"] and checks["full_english_hidden"] and checks["full_paragraph_linking"]
                window._set_right_tab(TAB_FULL)
                QApplication.processEvents()
                window._set_right_tab(TAB_STUDY)
                QApplication.processEvents()
        checks["window_size"] = [window.width(), window.height()]

        # 导入解析自检：在临时目录生成 txt/md/docx/pdf 并解析，验证打包后的依赖完整
        import tempfile

        from .importers import parse_file

        parsed: dict[str, int] = {}
        with tempfile.TemporaryDirectory(prefix="readtrans_selftest_") as tmp_dir:
            tmp = Path(tmp_dir)
            txt_path = tmp / "sample.txt"
            txt_path.write_text("Reading makes people wise.\n\nPractice makes perfect.", encoding="utf-8")
            parsed["txt"] = len(parse_file(txt_path).paragraphs)

            md_path = tmp / "sample.md"
            md_path.write_text("# Notes\n\nLearning **English** requires daily practice.", encoding="utf-8")
            parsed["md"] = len(parse_file(md_path).paragraphs)

            import docx

            docx_path = tmp / "sample.docx"
            document = docx.Document()
            document.add_paragraph("The global economy is changing rapidly.")
            document.add_paragraph("Policymakers must respond carefully.")
            document.save(str(docx_path))
            parsed["docx"] = len(parse_file(docx_path).paragraphs)

            pdf_path = tmp / "sample.pdf"
            pdf_path.write_bytes(
                _build_minimal_pdf(
                    [
                        "Artificial intelligence is transforming modern education.",
                        "Teachers remain essential for guiding deep understanding.",
                    ]
                )
            )
            parsed["pdf"] = len(parse_file(pdf_path).paragraphs)

        import olefile  # noqa: F401
        import lxml  # noqa: F401
        import pypdf  # noqa: F401
        import cryptography  # noqa: F401

        checks["importers"] = parsed
        ok = ok and all(count >= 1 for count in parsed.values())
    except Exception as exc:  # pragma: no cover - 自检失败路径
        import traceback

        checks["error"] = f"{exc}\n{traceback.format_exc()}"
        ok = False

    if screenshot_path:
        try:
            QApplication.processEvents()
            pixmap = window.grab()
            target = Path(screenshot_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            saved = pixmap.save(str(target), "PNG")
            checks["screenshot"] = {"path": str(target), "saved": bool(saved), "size": [pixmap.width(), pixmap.height()]}
            ok = ok and bool(saved)
        except Exception as exc:
            checks["screenshot_error"] = str(exc)
            ok = False

    checks["ok"] = ok
    if report_path:
        target = Path(report_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(checks, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if ok else 1


def run(argv: list[str] | None = None) -> int:
    """
    应用主入口。

    支持参数：
    --version                 打印版本号后退出；
    --self-test-report PATH   启动后执行自检并输出 JSON 报告；
    --screenshot PATH         启动后保存窗口截图为 PNG（可与自检同时使用）；
    --offscreen               使用 Qt 离屏平台运行（用于无桌面环境验证）。

    @param argv 命令行参数（默认取 sys.argv）
    @return 退出码
    @author user-lwl
    @date 2026-12-17
    """
    args = list(sys.argv if argv is None else argv)
    parser = argparse.ArgumentParser(prog=__app_name__, add_help=True)
    parser.add_argument("--version", action="store_true", help="显示版本号并退出")
    parser.add_argument("--self-test-report", default=None, help="执行快速自检并输出 JSON 报告")
    parser.add_argument("--screenshot", default=None, help="保存主窗口截图到指定 PNG 路径")
    parser.add_argument("--offscreen", action="store_true", help="使用 Qt 离屏平台运行")
    parser.add_argument("--data-dir", default=None, help="指定用户数据目录")
    known, _unknown = parser.parse_known_args(args[1:])

    if known.version:
        print(f"{__app_name__} {__version__}")
        return 0

    if known.offscreen and not os.environ.get("QT_QPA_PLATFORM"):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"

    app = _create_application(args)

    from PyQt5.QtCore import QTimer
    from PyQt5.QtWidgets import QMessageBox

    from .storage import AppData
    from .ui.main_window import MainWindow

    try:
        data = AppData.create(data_dir=known.data_dir)
    except Exception as exc:
        QMessageBox.critical(None, f"{__app_name__} 启动失败", f"无法加载应用数据：\n{exc}")
        return 1

    try:
        window = MainWindow(data)
    except Exception as exc:
        import traceback

        QMessageBox.critical(None, f"{__app_name__} 启动失败", f"界面初始化失败：\n{exc}\n\n{traceback.format_exc(limit=5)}")
        return 1

    window.show()
    _apply_dark_titlebar_hint(window)

    exit_code = [0]
    if known.self_test_report or known.screenshot:
        def _finish_self_test() -> None:
            exit_code[0] = run_self_test(window, data, known.self_test_report, known.screenshot)
            window.close()
            app.quit()

        QTimer.singleShot(600, _finish_self_test)
    else:
        QTimer.singleShot(0, lambda: _apply_dark_titlebar_hint(window))

    code = app.exec_()
    return exit_code[0] if (known.self_test_report or known.screenshot) else code


if __name__ == "__main__":
    sys.exit(run())
