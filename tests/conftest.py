# -*- coding: utf-8 -*-
"""
pytest 公共配置与夹具。

统一设置离屏 Qt 平台与项目导入路径，提供应用、主窗口与临时数据目录夹具。

作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 在测试模块导入 PyQt5 之前预先加载推理依赖，避免 onnxruntime 与 Qt 的加载顺序冲突
from readtrans.offline_translator import preload_runtime

preload_runtime()

# 默认使用 Qt 离屏平台，避免测试期间弹出窗口；需要验证真实渲染时可显式覆盖环境变量
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

RESOURCES = ROOT / "resources"
BUILTIN_PATH = RESOURCES / "builtin_articles.json"
DICT_PATH = RESOURCES / "dict.db"
SAMPLE_DOC = ROOT / ".cache" / "fixtures" / "sample_2020.doc"

# 依赖本地可选题库数据的测试用例（仓库不包含 builtin_articles.json，缺失时跳过）
_BUILTIN_REQUIRED_TESTS = {
    "test_builtin_library_is_readonly_and_valid",
    "test_corrupt_user_json_recovered",
    "test_reference_index_lookup",
    "test_tree_structure_and_counts",
    "test_startup_empty_state_and_user_selects_article",
    "test_builtin_article_loads_and_is_readonly",
    "test_lookup_word_and_vocab",
    "test_browser_selection_triggers_auto_lookup",
    "test_title_selection_triggers_lookup_and_translate",
    "test_reference_sentence_translation",
    "test_offline_sentence_translation_without_reference",
    "test_builtin_full_translation_ready_offline",
    "test_full_translation_click_highlights_article_paragraph",
    "test_import_edit_delete_flow",
    "test_search_filter_tree",
    "test_startup_no_auto_open_and_settings_persist",
    "test_screenshot_export",
    "test_topbar_no_duplicate_translate_button_and_spin_arrows",
    "test_delete_current_article_clears_active_search_filter",
}


def pytest_collection_modifyitems(config, items):
    """缺少本地可选题库时跳过依赖它的用例，保证干净克隆环境下测试可运行。"""
    if BUILTIN_PATH.exists():
        return
    skip_marker = pytest.mark.skip(reason="需要本地可选题库 resources/builtin_articles.json（不随仓库分发）")
    for item in items:
        if item.name in _BUILTIN_REQUIRED_TESTS:
            item.add_marker(skip_marker)


def _build_pdf_bytes(lines: list[str]) -> bytes:
    """
    生成仅含英文文本的最小 PDF 字节，避免测试依赖 PyMuPDF 写入 PDF。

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


@pytest.fixture()
def make_pdf(tmp_path):
    """返回用于生成最小英文 PDF 文件的工厂函数。"""

    def _make(filename: str, lines: list[str]) -> Path:
        target = tmp_path / filename
        target.write_bytes(_build_pdf_bytes(lines))
        return target

    return _make


@pytest.fixture(scope="session")
def qapp():
    """创建全局唯一的 QApplication。"""
    from readtrans.app import _create_application

    app = _create_application(["pytest"])
    yield app


@pytest.fixture()
def app_data(tmp_path):
    """为每个测试创建独立的用户数据目录。"""
    from readtrans.storage import AppData

    return AppData.create(data_dir=tmp_path / "data", builtin_path=BUILTIN_PATH, dict_path=DICT_PATH)


@pytest.fixture()
def window(qapp, app_data):
    """创建并显示主窗口，测试结束后关闭。"""
    from readtrans.ui.main_window import MainWindow

    win = MainWindow(app_data)
    win.show()
    qapp.processEvents()
    yield win
    win.close()
    qapp.processEvents()


def wait_until(qapp, condition, timeout: float = 10.0, interval: float = 0.03) -> bool:
    """处理事件循环直到条件成立或超时。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if condition():
            return True
        time.sleep(interval)
    qapp.processEvents()
    return bool(condition())
