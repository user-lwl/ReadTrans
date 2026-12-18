# -*- coding: utf-8 -*-
"""
PyQt5 界面与交互的自动化测试（离屏运行）。

覆盖目录树结构、文章加载与只读标记、划词查词、生词本、参考译文、
全文翻译、导入/编辑/删除用户文章、搜索过滤、字号与面板切换、对话框与截图。

作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from PyQt5.QtCore import QPoint, Qt
from PyQt5.QtWidgets import QApplication, QDialog, QLabel, QMessageBox, QPushButton, QScrollArea

from readtrans.models import Article
from readtrans.translator import BaseProvider, TranslationService
from readtrans.ui.dialogs import AboutDialog, EditArticleDialog, ImportResultDialog, SettingsDialog
from readtrans.ui.main_window import TAB_FULL, TAB_STUDY, TAB_VOCAB

ROLE_DATA = Qt.UserRole


class _EchoProvider(BaseProvider):
    """测试用翻译通道。"""

    label = "测试通道"

    def translate_chunk(self, text: str) -> str:
        return f"译文:{text}"


def _wait(qapp, condition, timeout: float = 10.0) -> bool:
    """等待后台任务完成并处理事件。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if condition():
            return True
        time.sleep(0.03)
    qapp.processEvents()
    return bool(condition())


def _find_item(root, predicate):
    """在树中深度优先查找满足条件的节点。"""
    stack = [root]
    while stack:
        item = stack.pop()
        if predicate(item):
            return item
        for i in range(item.childCount()):
            stack.append(item.child(i))
    return None


def _collect_visible_articles(item, out: list[str]) -> None:
    """收集树中可见的文章节点 ID。"""
    for i in range(item.childCount()):
        child = item.child(i)
        if child.isHidden():
            continue
        data = child.data(0, ROLE_DATA) or {}
        if data.get("type") == "article":
            out.append(str(data.get("id")))
        _collect_visible_articles(child, out)


# ----------------------------------------------------------------------
# 目录树与文章加载
# ----------------------------------------------------------------------
def test_tree_structure_and_counts(window):
    """目录树层级：内置文章（217 篇）→ 年份研考 → 考试 → 板块 → 文章，以及我的文章分组。"""
    tree = window.tree
    assert tree.topLevelItemCount() == 2
    builtin_root = tree.topLevelItem(0)
    my_root = tree.topLevelItem(1)
    assert "内置文章 · 217 篇" == builtin_root.text(0)
    assert my_root.text(0) == "我的文章 · 0 篇"
    assert not builtin_root.icon(0).isNull()
    assert not my_root.icon(0).isNull()
    assert my_root.childCount() == 1 and my_root.child(0).text(0) == "还没有导入文章"

    year_texts = [builtin_root.child(i).text(0) for i in range(builtin_root.childCount())]
    assert year_texts[0] == "2026年研考" and year_texts[-1] == "2000年研考"
    assert len(year_texts) == 27

    item_2020 = _find_item(builtin_root, lambda it: it.text(0) == "2020年研考")
    assert item_2020 is not None
    exams = [item_2020.child(i).text(0) for i in range(item_2020.childCount())]
    assert exams == ["英语（一）", "英语（二）"]
    en1 = item_2020.child(0)
    sections = [en1.child(i).text(0) for i in range(en1.childCount())]
    assert sections == ["阅读理解 Part A", "阅读理解 Part B"]
    part_a = en1.child(0)
    assert part_a.childCount() == 4
    ids = [part_a.child(i).data(0, ROLE_DATA)["id"] for i in range(4)]
    assert ids == ["en1-2020-text1", "en1-2020-text2", "en1-2020-text3", "en1-2020-text4"]
    part_b = en1.child(1)
    assert part_b.childCount() == 1
    assert part_b.child(0).data(0, ROLE_DATA)["id"] == "en1-2020-partb"

    item_2000 = _find_item(builtin_root, lambda it: it.text(0) == "2000年研考")
    assert item_2000.childCount() == 1
    assert item_2000.child(0).text(0) == "英语"
    assert item_2000.child(0).child(0).childCount() == 5

    item_2005 = _find_item(builtin_root, lambda it: it.text(0) == "2005年研考")
    old_exam = item_2005.child(0)
    assert old_exam.text(0) == "英语"
    assert old_exam.childCount() == 2
    assert old_exam.child(0).childCount() == 4
    assert old_exam.child(1).childCount() == 1
    assert old_exam.child(1).child(0).data(0, ROLE_DATA)["id"] == "old-2005-partb"


def test_startup_empty_state_and_user_selects_article(window, qapp):
    """启动时不自动打开文章，展示引导空状态；用户点击目录节点后才加载文章。"""
    assert window.current_article is None
    assert window.article_empty.isVisible()
    assert not window.article_header_bar.isVisible()
    assert not window.article_title.isVisible()
    assert not window.browser.isVisible()
    assert window.breadcrumb.text() == ""
    assert window.tree.currentItem() is None
    assert window.full_stack.currentWidget() is window.full_empty
    assert not window.full_copy_btn.isEnabled()
    # 未选择文章时年份节点保持折叠，不默认展开首年目录
    builtin_root = window.tree.topLevelItem(0)
    assert builtin_root.isExpanded()
    assert builtin_root.childCount() > 0
    assert all(not builtin_root.child(i).isExpanded() for i in range(builtin_root.childCount()))

    item = window._tree_items_by_article["en1-2020-text1"]
    window._expand_to_item(item)
    window.tree.setCurrentItem(item)
    qapp.processEvents()
    assert window.current_article is not None and window.current_article.id == "en1-2020-text1"
    assert not window.article_empty.isVisible()
    assert window.article_header_bar.isVisible()
    assert window.article_title.isVisible()
    assert window.browser.isVisible()
    assert window.article_title.text() == window.current_article.title


def test_builtin_article_loads_and_is_readonly(window, qapp):
    """加载内置文章：显示标题、只读徽标、隐藏编辑删除按钮，正文渲染完整。"""
    window._load_article("en1-2020-text1")
    qapp.processEvents()
    article = window.current_article
    assert article is not None and article.id == "en1-2020-text1"
    assert window.badge_label.isVisible()
    assert window.badge_label.text() == "内置文章 · 只读"
    assert not window.edit_btn.isVisible()
    assert not window.delete_btn.isVisible()
    assert window.article_title.text() == article.title
    assert "词" in window.article_meta.text() and "含参考译文" in window.article_meta.text()
    body = window.browser.toPlainText()
    assert article.paragraphs[0].en[:40] in body
    assert window.location_chip.text() == article.location_text
    assert window.breadcrumb.text() == article.location_text
    assert article.id in window.windowTitle() or article.title[:10] in window.windowTitle()

    # 对内置文章尝试编辑/删除：不弹出对话框，仅 Toast 提示只读
    window._edit_current_article()
    window._delete_current_article()
    qapp.processEvents()
    assert window.current_article.id == "en1-2020-text1"

    # 2000-2009 旧题无参考译文
    window._load_article("old-2005-text1")
    qapp.processEvents()
    assert "可用离线引擎生成全文译文" in window.article_meta.text()
    assert window.full_stack.currentWidget() is window.full_empty


# ----------------------------------------------------------------------
# 查词与生词本
# ----------------------------------------------------------------------
def test_lookup_word_and_vocab(window, qapp):
    """划词查词显示词典卡片，加入/移出生词本与生词本页同步更新。"""
    window._load_article("en1-2020-text1")
    qapp.processEvents()
    window._handle_selection("word", "abandon")
    qapp.processEvents()
    assert window.dict_content.isVisible()
    assert window.dict_word.text().lower() == "abandon"
    assert "放弃" in window.dict_meaning.text()
    assert window.dict_source_badge.text() == "离线词典"
    assert window.dict_tags_widget.isVisible()
    assert "加入生词本" in window.add_vocab_btn.text()
    assert window.tab_buttons[TAB_VOCAB].text() == "生词本"

    window._toggle_vocab()
    qapp.processEvents()
    assert window.data.vocab.contains("abandon")
    assert "已加入" in window.add_vocab_btn.text()
    assert window.tab_buttons[TAB_VOCAB].text() == "生词本 1"

    window._set_right_tab(TAB_VOCAB)
    qapp.processEvents()
    assert window.right_stack.currentIndex() == TAB_VOCAB
    assert window.vocab_summary.text() == "我的生词 · 1 个"
    words = [w.text() for w in window.vocab_scroll.findChildren(QLabel) if w.objectName() == "VocabWord"]
    assert words == ["abandon"]

    # 再次点击按钮移出生词本
    window._set_right_tab(TAB_STUDY)
    window._toggle_vocab()
    qapp.processEvents()
    assert not window.data.vocab.contains("abandon")
    assert window.tab_buttons[TAB_VOCAB].text() == "生词本"
    assert window.vocab_summary.text() == "我的生词 · 0 个"

    # 手动输入查词；大小写与词形变化
    window.word_input.setText("Studies")
    window._on_manual_lookup()
    qapp.processEvents()
    assert window.dict_word.text().lower() in ("study", "studies")
    assert window.dict_content.isVisible()

    # 空输入不崩溃
    window.word_input.setText("   ")
    window._on_manual_lookup()
    qapp.processEvents()


def test_clear_vocab_with_confirmation(window, qapp, monkeypatch):
    """清空生词本需要确认，确认后清空。"""
    window._lookup_word("abandon")
    window._toggle_vocab()
    window._lookup_word("serendipity")
    window._toggle_vocab()
    qapp.processEvents()
    assert window.data.vocab.count() == 2
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.No))
    window._clear_vocab()
    assert window.data.vocab.count() == 2
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    window._clear_vocab()
    qapp.processEvents()
    assert window.data.vocab.count() == 0
    assert window.vocab_summary.text() == "我的生词 · 0 个"


def test_browser_selection_triggers_auto_lookup(window, qapp):
    """在阅读区实际选中单词后，防抖计时器自动触发离线查词。"""
    window._load_article("en1-2020-text1")
    qapp.processEvents()
    first_word = window.current_article.sentences[0].text.split()[1]  # "group"
    assert window.browser.find(first_word)
    qapp.processEvents()
    assert _wait(qapp, lambda: window.dict_content.isVisible() and window.dict_word.text().lower() == first_word.lower(), timeout=5)
    assert window.right_stack.currentIndex() == TAB_STUDY

    # 关闭自动查词后，选中单词不再触发查询
    window._reset_lookup_cards()
    window.auto_lookup = False
    qapp.processEvents()
    assert window.browser.find(first_word)
    qapp.processEvents()
    time.sleep(0.35)
    qapp.processEvents()
    assert not window.dict_content.isVisible()


def test_title_selection_triggers_lookup_and_translate(window, qapp):
    """中间栏文章标题中的单词与句子选中后也能触发查词与翻译。"""
    window._load_article("en1-2020-text1")
    qapp.processEvents()
    window.translator = TranslationService(cache=window.data.cache, providers=[_EchoProvider()])
    title_text = "Abandon study habits"
    window.article_title.setText(title_text)

    # 选中标题中的单词触发查词典
    window.article_title.setSelection(0, len("Abandon"))
    window._on_title_selection_changed()
    ok = _wait(qapp, lambda: window.dict_content.isVisible() and window.dict_word.text().lower() == "abandon", timeout=5)
    assert ok, "标题选词查词未触发"

    # 选中整个标题句子触发翻译
    window._reset_lookup_cards()
    window.article_title.setSelection(0, len(title_text))
    window._on_title_selection_changed()
    ok = _wait(qapp, lambda: window.sentence_result.isVisible() and bool(window.sentence_trans.text().strip()), timeout=10)
    assert ok, "标题选句翻译未触发"
    assert window.sentence_trans.text() == f"译文:{title_text}"
    assert title_text in window.sentence_source.text()

    # 关闭自动查词后标题选区不再自动触发
    window._reset_lookup_cards()
    window.auto_lookup = False
    window.article_title.setSelection(0, len("Abandon"))
    window._on_title_selection_changed()
    time.sleep(0.35)
    qapp.processEvents()
    assert not window.dict_content.isVisible()
    window.auto_lookup = True


# ----------------------------------------------------------------------
# 句段翻译与全文翻译
# ----------------------------------------------------------------------
def test_reference_sentence_translation(window, qapp):
    """内置文章划选句子/段落优先命中参考译文，无需联网。"""
    window._load_article("en1-2020-text1")
    qapp.processEvents()
    article = window.current_article
    sentence = next(s for s in article.sentences if s.zh)
    window._handle_selection("sentence", sentence.text)
    qapp.processEvents()
    assert window.sentence_result.isVisible()
    assert window.sentence_trans.text() == sentence.zh
    assert window.sentence_badge.text() == "参考译文"
    assert window.copy_translation_btn.isEnabled()
    assert window.sentence_source.text() == " ".join(sentence.text.split())
    window._copy_translation()
    qapp.processEvents()
    assert QApplication.clipboard().text() == sentence.zh

    para = next(p for p in article.paragraphs if p.zh and p.en != sentence.text)
    window._handle_selection("sentence", para.en)
    qapp.processEvents()
    assert window.sentence_result.isVisible()
    assert window.sentence_trans.text()
    assert "参考" in window.sentence_badge.text()


def test_offline_sentence_translation_without_reference(window, qapp):
    """无参考译文的文章使用本地离线引擎翻译句子，徽标显示“离线翻译”。"""
    window._load_article("old-2005-text1")
    qapp.processEvents()
    window._handle_selection("sentence", "Reading makes people wise.")
    ok = _wait(
        qapp,
        lambda: window.sentence_result.isVisible() and bool(window.sentence_trans.text().strip()) and bool(window._last_translation_provider),
        timeout=30,
    )
    assert ok, "离线翻译超时"
    translated = window.sentence_trans.text()
    assert any("\u4e00" <= ch <= "\u9fff" for ch in translated)
    assert window.sentence_badge.text().startswith("离线翻译")
    assert window.sentence_badge.objectName() == "SourceBadge"
    assert window._last_translation_provider == "离线翻译"


def test_builtin_full_translation_ready_offline(window, qapp):
    """内置文章全文译文离线即就绪：逐段对照、进度与复制。"""
    window._load_article("en1-2020-text1")
    qapp.processEvents()
    article = window.current_article
    window._on_translate_all_clicked()
    qapp.processEvents()
    assert window.right_stack.currentIndex() == TAB_FULL
    assert not window.full_loading
    assert window.full_done_count == 0
    assert window.full_status.text() == f"全文译文 · 已译 {len(article.paragraphs)}/{len(article.paragraphs)} 段"
    assert "内置参考译文已就绪" in window.full_hint.text()
    assert not window.full_action_btn.isVisible()
    assert window.full_stack.currentWidget() is window.full_browser
    text = window.full_browser.toPlainText()
    # 全文译文页只展示中文，英文标题与英文段落不重复出现
    assert article.display_title() not in text
    assert article.paragraphs[0].en[:30] not in text
    assert article.paragraphs[0].zh[:20] in text
    # 标题译文由离线引擎生成后同样显示在全文页
    ok = _wait(qapp, lambda: bool(window.full_title_zh), timeout=30)
    assert ok, "标题离线翻译超时"
    title_zh = window.full_title_zh or ""
    assert any("\u4e00" <= ch <= "\u9fff" for ch in title_zh)
    assert window.full_title_source.startswith("离线翻译")
    text = window.full_browser.toPlainText()
    assert title_zh in text
    assert article.display_title() not in text
    assert window.full_copy_btn.isEnabled()
    window._copy_full_translation()
    qapp.processEvents()
    clipboard = QApplication.clipboard().text()
    assert title_zh in clipboard
    assert article.paragraphs[0].zh in clipboard
    assert "\n\n" in clipboard


def test_full_translation_click_highlights_article_paragraph(window, qapp):
    """点击全文译文中的中文段落时，中间正文对应英文段落高亮并可滚动定位。"""
    window._load_article("en1-2020-text1")
    qapp.processEvents()
    window.translator = TranslationService(cache=window.data.cache, providers=[_EchoProvider()])
    window._on_translate_all_clicked()
    qapp.processEvents()
    assert _wait(qapp, lambda: bool(window.full_title_zh), timeout=10)
    qapp.processEvents()
    article = window.current_article

    # 译文文档块与段落索引应一一对应（标题块 + 各段译文块）
    assert len(window._full_block_to_para) == len(article.paragraphs)
    assert len(window._full_para_to_block) == len(article.paragraphs)
    assert 0 not in window._full_block_to_para
    assert window._full_para_to_block[0] == 1

    # 模拟点击译文区第 2 段（索引 1）
    block_no = window._full_para_to_block[1]
    block = window.full_browser.document().findBlockByNumber(block_no)
    assert block.isValid()
    rect = window.full_browser.document().documentLayout().blockBoundingRect(block)
    bar = window.full_browser.verticalScrollBar()
    bar.setValue(max(0, min(int(rect.top()) - 10, bar.maximum())))
    qapp.processEvents()
    pos = QPoint(12, int(rect.top() - bar.value() + rect.height() / 2))
    window._on_full_browser_mouse_release(pos)
    qapp.processEvents()

    assert window._linked_para_index == 1
    middle_sels = window.browser.extraSelections()
    assert len(middle_sels) == 1
    middle_block = window.browser.document().findBlock(middle_sels[0].cursor.selectionStart())
    assert middle_block.blockNumber() == 1
    assert middle_block.text().startswith(article.paragraphs[1].en[:20])
    full_sels = window.full_browser.extraSelections()
    assert len(full_sels) == 1
    full_block = window.full_browser.document().findBlock(full_sels[0].cursor.selectionStart())
    assert full_block.blockNumber() == block_no

    # 切换文章后清除联动高亮
    window._load_article("en1-2020-text2")
    qapp.processEvents()
    assert window._linked_para_index == -1
    assert window.browser.extraSelections() == []


# ----------------------------------------------------------------------
# 导入、编辑、删除用户文章
# ----------------------------------------------------------------------
def test_import_edit_delete_flow(window, qapp, tmp_path, monkeypatch):
    """导入多格式文章 → 加载 → 模拟离线翻译 → 编辑 → 删除 → 回到内置文章。"""
    txt = tmp_path / "my_story.txt"
    txt.write_text(
        "Learning a language takes patience and daily practice.\n\nSmall steps every day lead to big progress over time.",
        encoding="utf-8",
    )
    md = tmp_path / "notes.md"
    md.write_text("# Reading Notes\n\nReading widely helps learners understand different cultures.\n\nIt also builds vocabulary naturally.", encoding="utf-8")
    bad = tmp_path / "ignored.xyz"
    bad.write_text("unsupported", encoding="utf-8")

    # 用替代对话框避免离线测试阻塞
    shown_results: list[object] = []
    monkeypatch.setattr(ImportResultDialog, "exec_", lambda self: shown_results.append(self) or 0)

    window._import_paths([str(txt), str(md), str(bad)])
    ok = _wait(qapp, lambda: len(window.data.library.user_articles) == 2, timeout=15)
    assert ok, "导入超时"
    qapp.processEvents()
    _wait(qapp, lambda: window._active_import_progress is None, timeout=5)
    qapp.processEvents()
    # 含不支持格式时会弹导入结果对话框
    assert shown_results
    shown_text = " ".join(label.text() for label in shown_results[0].findChildren(QLabel))
    assert "失败 1 个文件" in shown_text and "ignored.xyz" in shown_text and "暂不支持" in shown_text

    users = window.data.library.user_articles
    assert len(users) == 2
    first = users[0]
    assert window.current_article is not None and window.current_article.id == first.id
    assert window.edit_btn.isVisible() and window.delete_btn.isVisible()
    assert not window.badge_label.isVisible()
    assert "导入" in window.article_meta.text()
    assert window.tree.topLevelItem(1).text(0) == "我的文章 · 2 篇"
    assert first.paragraphs[0].en.startswith("Learning a language")
    assert "Learning a language" in window.browser.toPlainText()

    # 使用测试通道对用户文章做句段翻译
    window.translator = TranslationService(cache=window.data.cache, providers=[_EchoProvider()])
    window.word_input.setText("Learning a language takes patience.")
    window._on_manual_lookup()
    qapp.processEvents()
    ok = _wait(qapp, lambda: window.sentence_result.isVisible() and bool(window._last_translation_provider), timeout=10)
    assert ok
    assert window.sentence_trans.text().startswith("译文:")
    assert "测试通道" in window.sentence_badge.text()
    assert window.sentence_badge.objectName() == "SourceBadge"

    # 全文翻译（逐段生成）
    window._on_translate_all_clicked()
    qapp.processEvents()
    ok = _wait(qapp, lambda: not window.full_loading and window.full_stack.currentWidget() is window.full_browser, timeout=15)
    assert ok, "全文翻译未完成"
    qapp.processEvents()
    assert window.full_status.text() == "全文译文 · 已译 2/2 段"
    assert "译文:" in window.full_browser.toPlainText()
    assert not window.full_action_btn.isVisible()
    # 标题同样翻译并显示在全文译文页
    ok = _wait(qapp, lambda: bool(window.full_title_zh), timeout=10)
    assert ok, "标题翻译未完成"
    assert window.full_title_zh == f"译文:{first.title}"
    full_text = window.full_browser.toPlainText()
    lines = [ln for ln in full_text.splitlines() if ln.strip()]
    assert window.full_title_zh in full_text
    assert lines[0] == window.full_title_zh
    assert first.title not in lines
    assert first.paragraphs[0].en not in lines

    # 编辑文章（替换编辑对话框）
    class _FakeEditDialog:
        def __init__(self, parent, title, body_text, original_filename=""):
            self.result_title = "Renamed by Test"
            self.result_paragraphs = ["Updated first paragraph for testing.", "Updated second paragraph."]

        def exec_(self):
            return QDialog.Accepted

    monkeypatch.setattr("readtrans.ui.main_window.EditArticleDialog", _FakeEditDialog)
    window._edit_current_article()
    qapp.processEvents()
    edited = window.data.library.get(first.id)
    assert edited.title == "Renamed by Test"
    assert edited.paragraphs[0].en == "Updated first paragraph for testing."
    assert window.current_article.id == first.id
    assert window.article_title.text() == "Renamed by Test"
    assert "Updated first paragraph" in window.browser.toPlainText()
    assert "Renamed by Test" in window.tree.topLevelItem(1).child(0).text(0)

    # 取消编辑不应修改
    class _CancelEditDialog(_FakeEditDialog):
        def exec_(self):
            return QDialog.Rejected

    monkeypatch.setattr("readtrans.ui.main_window.EditArticleDialog", _CancelEditDialog)
    window._edit_current_article()
    assert window.data.library.get(first.id).title == "Renamed by Test"

    # 删除当前用户文章（确认）
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    window._delete_user_article(first.id)
    qapp.processEvents()
    assert window.data.library.get(first.id) is None
    assert len(window.data.library.user_articles) == 1
    assert window.current_article is not None and window.current_article.id == users[1].id
    assert window.tree.topLevelItem(1).text(0) == "我的文章 · 1 篇"

    # 删除最后一篇后回到内置文章
    second_id = users[1].id
    window._delete_user_article(second_id)
    qapp.processEvents()
    assert window.data.library.user_articles == []
    assert window.current_article is not None and window.current_article.is_builtin
    assert window.tree.topLevelItem(1).text(0) == "我的文章 · 0 篇"


def test_import_docx_doc_pdf_via_window(window, qapp, tmp_path, monkeypatch, make_pdf):
    """通过界面导入 docx / pdf / 旧版 doc 并选中第一篇。"""
    docx = pytest.importorskip("docx")
    files: list[str] = []

    docx_path = tmp_path / "essay.docx"
    document = docx.Document()
    document.add_paragraph("The Internet has changed the way people learn and communicate with each other.")
    document.add_paragraph("Students can now access courses and libraries from anywhere in the world.")
    document.save(str(docx_path))
    files.append(str(docx_path))

    pdf_path = make_pdf(
        "paper.pdf",
        [
            "Climate change affects agriculture and water resources around the world.",
            "Scientists call for immediate action to reduce carbon emissions.",
        ],
    )
    files.append(str(pdf_path))

    sample_doc = Path(__file__).resolve().parent.parent / ".cache" / "fixtures" / "sample_2020.doc"
    if sample_doc.exists():
        import shutil

        target = tmp_path / "sample_2020.doc"
        shutil.copyfile(sample_doc, target)
        files.append(str(target))

    shown: list[object] = []
    monkeypatch.setattr(ImportResultDialog, "exec_", lambda self: shown.append(self) or 0)
    window._import_paths(files)
    assert _wait(qapp, lambda: len(window.data.library.user_articles) == len(files), timeout=30)
    qapp.processEvents()
    _wait(qapp, lambda: window._active_import_progress is None, timeout=5)
    qapp.processEvents()
    assert not shown
    formats = {a.format for a in window.data.library.user_articles}
    assert "docx" in formats and "pdf" in formats
    if sample_doc.exists():
        assert "doc" in formats
    assert window.current_article is not None and window.current_article.is_user
    assert window.edit_btn.isVisible()


# ----------------------------------------------------------------------
# 搜索、字号、面板切换、设置与关于
# ----------------------------------------------------------------------
def test_search_filter_tree(window, qapp):
    """搜索过滤目录树，清空后恢复默认展开。"""
    window.search_edit.setText("2020")
    qapp.processEvents()
    builtin_root = window.tree.topLevelItem(0)
    visible_years = []
    for i in range(builtin_root.childCount()):
        item = builtin_root.child(i)
        if not item.isHidden():
            visible_years.append(item.text(0))
    assert "2020年研考" in visible_years
    assert all(y.startswith("2020") for y in visible_years)
    assert window.tree.topLevelItem(1).isHidden()

    window.search_edit.setText("2020年研考")
    qapp.processEvents()
    visible_years = [builtin_root.child(i).text(0) for i in range(builtin_root.childCount()) if not builtin_root.child(i).isHidden()]
    assert visible_years == ["2020年研考"]
    qa_ids: list[str] = []
    _collect_visible_articles(builtin_root, qa_ids)
    assert "en1-2020-text1" in qa_ids and "en1-2019-text1" not in qa_ids

    window.search_edit.setText("英语二")
    qapp.processEvents()
    visible_ids: list[str] = []
    _collect_visible_articles(builtin_root, visible_ids)
    assert visible_ids and all("en2-" in aid or aid.endswith("-partb") for aid in visible_ids)
    # 至少应筛出 2020 年英语二的 5 篇
    assert "en2-2020-text1" in visible_ids
    assert "en1-2020-text1" not in visible_ids

    window.search_edit.setText("donkey")
    qapp.processEvents()
    visible_ids = []
    _collect_visible_articles(builtin_root, visible_ids)
    assert "en1-2026-text1" in visible_ids
    assert len(visible_ids) < 10

    # 搜索“内置文章”应能匹配全部内置文章
    window.search_edit.setText("内置文章")
    qapp.processEvents()
    visible_ids = []
    _collect_visible_articles(builtin_root, visible_ids)
    assert len(visible_ids) == 217

    window.search_edit.clear()
    qapp.processEvents()
    visible_ids = []
    _collect_visible_articles(builtin_root, visible_ids)
    assert len(visible_ids) == 217
    assert not window.tree.topLevelItem(1).isHidden()


def test_font_size_and_panel_toggles(window, qapp):
    """字号增减与复位、左右面板显示切换均生效并持久化。"""
    assert window.font_px == 21
    assert window.font_label.text() == "21"
    window._change_font_size(2)
    qapp.processEvents()
    assert window.font_px == 23
    assert window.font_label.text() == "23"
    assert window.data.settings.get("article_font_size") == 23
    window._change_font_size(-1)
    assert window.font_px == 22
    for _ in range(20):
        window._change_font_size(5)
    assert window.font_px == 34
    for _ in range(20):
        window._change_font_size(-5)
    assert window.font_px == 16
    window._reset_font_size()
    qapp.processEvents()
    assert window.font_px == 21
    assert window.data.settings.get("article_font_size") == 21

    # 隐藏 / 显示左侧目录
    assert window.sidebar.isVisible()
    window._set_left_panel_visible(False)
    qapp.processEvents()
    assert not window.sidebar.isVisible()
    assert window.data.settings.get("left_panel_visible") is False
    # 隐藏时触发切换右侧页签会自动恢复右侧面板显示
    window._set_right_panel_visible(False)
    qapp.processEvents()
    assert not window.right_panel.isVisible()
    window._set_right_tab(TAB_FULL)
    qapp.processEvents()
    assert window.right_panel.isVisible()
    assert window.right_stack.currentIndex() == TAB_FULL
    window._set_left_panel_visible(True)
    qapp.processEvents()
    assert window.sidebar.isVisible()
    window._set_right_panel_visible(True)
    qapp.processEvents()
    assert window.right_panel.isVisible()


def test_right_tab_switching(window, qapp):
    """右侧三个页签切换与按钮选中状态。"""
    for index in (TAB_STUDY, TAB_FULL, TAB_VOCAB, TAB_STUDY):
        window._set_right_tab(index)
        qapp.processEvents()
        assert window.right_stack.currentIndex() == index
        for i, button in enumerate(window.tab_buttons):
            assert button.isChecked() == (i == index)


def test_startup_no_auto_open_and_settings_persist(qapp, tmp_path):
    """重新打开应用时不自动打开上次文章，仅恢复字号等界面设置。"""
    from readtrans.storage import AppData
    from readtrans.ui.main_window import MainWindow

    data_dir = tmp_path / "persist"
    data = AppData.create(data_dir=data_dir, builtin_path=Path(__file__).resolve().parent.parent / "resources" / "builtin_articles.json", dict_path=Path(__file__).resolve().parent.parent / "resources" / "dict.db")
    win = MainWindow(data)
    win.show()
    qapp.processEvents()
    win._load_article("en2-2019-text2")
    win._change_font_size(1)
    qapp.processEvents()
    win.close()
    qapp.processEvents()

    data2 = AppData.create(data_dir=data_dir, builtin_path=data.builtin_path, dict_path=data.dict_path)
    win2 = MainWindow(data2)
    win2.show()
    qapp.processEvents()
    try:
        assert win2.current_article is None
        assert win2.article_empty.isVisible()
        assert win2.tree.currentItem() is None
        assert win2.font_px == 22
    finally:
        win2.close()
        qapp.processEvents()


def test_dialogs_construct_and_about_contains_author(window, qapp):
    """设置、关于、编辑与导入结果对话框可正常构造并展示关键信息。"""
    about = AboutDialog(window, window.data)
    texts = [w.text() for w in about.findChildren(QLabel)]
    joined = "\n".join(texts)
    assert "user-lwl" in joined
    assert "https://www.user-lwl.cn/" in joined
    assert "https://github.com/user-lwl" in joined
    assert "ReadTrans ©2026 by user-lwl" in joined
    assert "词典" in joined
    # 来源明细已移至 README，关于对话框不再重复展示
    assert "内置真题、词典与翻译模型来源" not in joined
    assert "Helsinki-NLP" not in joined
    assert "skywind3000/ECDICT" not in joined
    about.show()
    qapp.processEvents()
    avail = qapp.primaryScreen().availableGeometry()
    about_frame = about.frameGeometry()
    assert about_frame.top() >= avail.top() and about_frame.left() >= avail.left()
    assert about_frame.bottom() <= avail.bottom() and about_frame.right() <= avail.right()
    about.close()

    settings = SettingsDialog(window, window.data)
    assert settings.size_spin.minimum() == 16 and settings.size_spin.maximum() == 34
    assert settings.offline_radio.isChecked() and not settings.online_radio.isChecked()
    assert isinstance(settings.findChild(QScrollArea), QScrollArea)
    # 屏幕较矮时对话框可收缩，内容放入滚动区，底部按钮仍完整落在可用区域内
    settings.resize(560, 430)
    settings.show()
    qapp.processEvents()
    settings_frame = settings.frameGeometry()
    assert settings_frame.top() >= avail.top() and settings_frame.left() >= avail.left()
    assert settings_frame.bottom() <= avail.bottom() and settings_frame.right() <= avail.right()
    assert settings.height() <= 460
    settings.close()

    edit = EditArticleDialog(window, "Demo Title", "First paragraph.\n\nSecond paragraph.", "demo.txt")
    assert edit.title_edit.text() == "Demo Title"
    edit.close()

    from types import SimpleNamespace

    result = ImportResultDialog(
        window,
        [
            {"path": "ok.txt", "doc": SimpleNamespace(title="OK", word_count=12), "error": ""},
            {"path": "bad.xyz", "doc": None, "error": "暂不支持"},
        ],
    )
    result.close()
    qapp.processEvents()


def test_screenshot_export(window, qapp, tmp_path):
    """主窗口可正常抓取并保存截图（不同窗口尺寸）。"""
    window._load_article("en1-2020-text1")
    qapp.processEvents()
    for width, height in ((940, 620), (1366, 768)):
        window.resize(width, height)
        qapp.processEvents()
        target = tmp_path / f"shot_{width}x{height}.png"
        saved = window.grab().save(str(target), "PNG")
        assert saved and target.exists() and target.stat().st_size > 1000


def test_settings_translation_mode_switch(window, qapp):
    """设置对话框可切换在线/离线翻译方式，保存后主窗口翻译服务同步更新。"""
    from readtrans.translator import OfflineProvider, OnlineProvider

    assert window.translator.mode == "offline"
    assert isinstance(window.translator.providers[0], OfflineProvider)

    settings = SettingsDialog(window, window.data)
    assert settings.offline_radio.isChecked()
    settings.online_radio.setChecked(True)
    settings._save()
    qapp.processEvents()
    assert window.data.settings.get("translation_mode") == "online"

    window._apply_settings_from_store()
    assert window.translator.mode == "online"
    assert isinstance(window.translator.providers[0], OnlineProvider)
    assert isinstance(window.translator.providers[-1], OfflineProvider)

    settings_online = SettingsDialog(window, window.data)
    assert settings_online.online_radio.isChecked()
    settings_online.offline_radio.setChecked(True)
    settings_online._save()
    qapp.processEvents()
    window._apply_settings_from_store()
    assert window.data.settings.get("translation_mode") == "offline"
    assert window.translator.mode == "offline"
    assert [type(p) for p in window.translator.providers] == [OfflineProvider]


def test_topbar_no_duplicate_translate_button_and_spin_arrows(window, qapp):
    """顶部不再显示重复的“全文翻译”按钮，右侧全文译文标签可直接切换；字号微调框箭头样式资源齐全。"""
    from readtrans.paths import resource_path
    from readtrans.ui import theme

    assert not hasattr(window, "translate_all_btn")
    duplicate_buttons = [b for b in window.findChildren(QPushButton) if b.text().strip() == "全文翻译"]
    assert duplicate_buttons == []
    assert window.tab_buttons[TAB_FULL].text() == "全文译文"

    window._load_article("old-2005-text1")
    qapp.processEvents()
    window.tab_buttons[TAB_FULL].click()
    qapp.processEvents()
    assert window.right_stack.currentIndex() == TAB_FULL
    assert window.full_stack.currentWidget() is window.full_empty

    up_arrow = resource_path("arrow_up.svg")
    down_arrow = resource_path("arrow_down.svg")
    assert up_arrow.is_file() and down_arrow.is_file()
    qss = theme.build_stylesheet()
    assert "QSpinBox::up-arrow" in qss and "QSpinBox::down-arrow" in qss
    assert "arrow_up.svg" in qss and "arrow_down.svg" in qss


def test_delete_write_failure_is_handled_without_crash(window, qapp, monkeypatch):
    """删除文章写盘失败时只提示错误，不向外抛异常（避免槽函数异常终止进程）。"""
    warnings: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: warnings.append(str(a[2])) or QMessageBox.Ok))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    article = window.data.library.add_user_article("Delete Fail", ["Delete failure test paragraph."])
    window._refresh_tree()
    window._load_article(article.id)
    qapp.processEvents()

    def _fail_delete(_article_id):
        raise OSError("磁盘空间不足")

    monkeypatch.setattr(window.data.library, "delete_user_article", _fail_delete)
    window._delete_user_article(article.id)
    qapp.processEvents()
    assert warnings and "磁盘空间不足" in warnings[0]
    assert window.current_article is not None and window.current_article.id == article.id
    assert window.data.library.get(article.id) is not None


def test_delete_current_article_clears_active_search_filter(window, qapp, monkeypatch):
    """搜索过滤生效时删除当前文章，自动切换的新文章应在目录树中可见并被选中。"""
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    article = window.data.library.add_user_article("Filter Delete", ["Filter delete test paragraph content."])
    window._refresh_tree()
    window._load_article(article.id)
    qapp.processEvents()
    window.search_edit.setText("绝对不存在的搜索词xyz")
    qapp.processEvents()
    window._delete_user_article(article.id)
    qapp.processEvents()
    assert window.search_edit.text() == ""
    assert window.data.library.get(article.id) is None
    assert window.current_article is not None and window.current_article.id != article.id
    current_item = window.tree.currentItem()
    assert current_item is not None and not current_item.isHidden()
    assert (current_item.data(0, ROLE_DATA) or {}).get("id") == window.current_article.id


def test_startup_with_corrupt_window_size_settings(qapp, tmp_path):
    """设置文件中窗口尺寸损坏时仍可正常启动，不因异常值崩溃。"""
    from readtrans.storage import AppData
    from readtrans.ui.main_window import MainWindow

    data_dir = tmp_path / "corrupt_settings"
    data_dir.mkdir()
    (data_dir / "settings.json").write_text(
        '{"window_width": "abc", "window_height": "xyz", "auto_lookup": "false"}',
        encoding="utf-8",
    )
    data = AppData.create(
        data_dir=data_dir,
        builtin_path=Path(__file__).resolve().parent.parent / "resources" / "builtin_articles.json",
        dict_path=Path(__file__).resolve().parent.parent / "resources" / "dict.db",
    )
    win = MainWindow(data)
    win.show()
    qapp.processEvents()
    try:
        assert win.current_article is None
        assert win.article_empty.isVisible()
        assert win.auto_lookup is False
    finally:
        win.close()
        qapp.processEvents()
