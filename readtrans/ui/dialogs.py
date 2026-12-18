# -*- coding: utf-8 -*-
"""
对话框集合。

包含文章编辑、导入结果、设置与关于对话框。
作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PyQt5.QtCore import QSize, Qt, QTimer, QUrl
from PyQt5.QtGui import QDesktopServices, QKeySequence
from PyQt5.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QShortcut,
    QSizePolicy,
    QSpinBox,
    QStyle,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .. import __author__, __author_url__, __copyright__, __github_url__, __version__
from ..paths import APP_NAME, notices_path
from ..storage import AppData, MAX_FONT_SIZE, MIN_FONT_SIZE
from ..textutil import letter_count, paragraphs_to_text, split_paragraphs, word_count
from . import icons, theme


def _fit_dialog_to_available_screen(dialog: QDialog) -> None:
    """
    将对话框尺寸与位置限制在屏幕可用区域内，避免底部被任务栏遮挡。

    @param dialog 目标对话框
    @author user-lwl
    @date 2026-12-17
    """
    if QApplication.instance() is None:
        return
    screen = None
    parent = dialog.parentWidget()
    if parent is not None:
        try:
            screen = parent.screen()
        except Exception:
            screen = None
    if screen is None:
        screen = QApplication.primaryScreen()
    if screen is None:
        return
    avail = screen.availableGeometry()
    if avail.width() <= 0 or avail.height() <= 0:
        return
    title_height = 0
    style = dialog.style()
    if style is not None:
        try:
            title_height = int(style.pixelMetric(QStyle.PM_TitleBarHeight))
        except Exception:
            title_height = 0
    margin = 12
    max_w = max(320, avail.width() - margin * 2)
    max_h = max(220, avail.height() - title_height - margin * 2)
    min_w = min(dialog.minimumWidth(), max_w)
    min_h = min(dialog.minimumHeight(), max_h)
    dialog.setMinimumSize(min_w, min_h)
    width = min(max(dialog.width(), min_w), max_w)
    height = min(max(dialog.height(), min_h), max_h)
    if width != dialog.width() or height != dialog.height():
        dialog.resize(width, height)
    frame_w = width
    frame_h = height + title_height
    if parent is not None and parent.isVisible():
        anchor = parent.frameGeometry().center()
    else:
        anchor = avail.center()
    x = anchor.x() - frame_w // 2
    y = anchor.y() - frame_h // 2
    max_x = avail.right() - frame_w + 1
    max_y = avail.bottom() - frame_h + 1
    x = max(avail.left(), min(x, max_x)) if max_x >= avail.left() else avail.left()
    min_top = avail.top() + title_height
    y = max(min_top, min(y, max_y)) if max_y >= min_top else avail.top()
    dialog.move(x, y)


class _SafeDialog(QDialog):
    """显示前自动适配屏幕可用区域的对话框基类。"""

    def showEvent(self, event) -> None:  # noqa: N802 - Qt 命名
        """
        显示前及显示后首轮事件循环中将对话框限制在屏幕可用区域内。

        @param event 显示事件
        @author user-lwl
        @date 2026-12-17
        """
        _fit_dialog_to_available_screen(self)
        super().showEvent(event)
        QTimer.singleShot(0, self._ensure_on_screen)

    def _ensure_on_screen(self) -> None:
        """
        显示后再次校正在屏幕可用区域内的位置与尺寸。

        @author user-lwl
        @date 2026-12-17
        """
        if self.isVisible():
            _fit_dialog_to_available_screen(self)


def _make_button(text: str, object_name: str, icon_name: str | None = None, icon_color: str | None = None) -> QPushButton:
    """
    创建统一样式的按钮。

    @param text 按钮文字
    @param object_name 对象名（用于 QSS 选择）
    @param icon_name 可选图标名
    @param icon_color 可选图标颜色
    @return QPushButton
    @author user-lwl
    @date 2026-12-17
    """
    button = QPushButton(text)
    button.setObjectName(object_name)
    button.setCursor(Qt.PointingHandCursor)
    if icon_name:
        button.setIcon(icons.get_icon(icon_name, icon_color or theme.TEXT_SECONDARY, 16))
        button.setIconSize(QSize(16, 16))
    return button


class NoticesDialog(QDialog):
    """第三方许可声明对话框：展示随程序分发的 THIRD_PARTY_NOTICES.md 内容。"""

    def __init__(self, parent: QWidget | None, notices_text: str):
        """
        初始化第三方许可声明对话框。

        @param parent 父窗口
        @param notices_text Markdown 格式的第三方许可声明文本
        @author user-lwl
        @date 2026-12-18
        """
        super().__init__(parent)
        self.setWindowTitle("第三方许可声明")
        self.setModal(True)
        self.resize(720, 600)
        self.setMinimumSize(560, 420)
        self.setWindowIcon(icons.brand_icon())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)
        viewer = QTextBrowser()
        viewer.setObjectName("NoticesBrowser")
        viewer.setOpenExternalLinks(True)
        viewer.setMarkdown(notices_text or "未找到第三方许可声明文件。")
        viewer.setStyleSheet(
            f"QTextBrowser {{ background:{theme.PAPER}; color:{theme.TEXT}; border:1px solid {theme.BORDER}; border-radius:10px; padding:10px; }}"
        )
        layout.addWidget(viewer, 1)
        button_row = QHBoxLayout()
        button_row.addStretch(1)
        close_button = _make_button("关闭", "PrimaryButton")
        close_button.setMinimumWidth(88)
        close_button.clicked.connect(self.accept)
        button_row.addWidget(close_button)
        layout.addLayout(button_row)


class EditArticleDialog(_SafeDialog):
    """编辑用户文章标题与正文。"""

    def __init__(self, parent: QWidget | None, title: str, body_text: str, original_filename: str = ""):
        """
        初始化编辑对话框。

        @param parent 父窗口
        @param title 当前标题
        @param body_text 当前正文纯文本（空行分段）
        @param original_filename 原始文件名（仅展示）
        @author user-lwl
        @date 2026-12-17
        """
        super().__init__(parent)
        self.setWindowTitle("编辑文章")
        self.setModal(True)
        self.resize(860, 680)
        self.setMinimumSize(640, 520)
        self.setWindowIcon(icons.brand_icon())
        self.result_title = title
        self.result_paragraphs: list[str] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 20)
        layout.setSpacing(12)

        header = QLabel("编辑我的文章")
        header.setObjectName("DialogTitle")
        layout.addWidget(header)
        subtitle_text = "修改标题与正文，保存后立即生效。段落之间请用空行分隔。"
        if original_filename:
            subtitle_text += f"  原始文件：{original_filename}"
        subtitle = QLabel(subtitle_text)
        subtitle.setObjectName("DialogSubtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        title_label = QLabel("文章标题")
        title_label.setObjectName("FieldLabel")
        layout.addWidget(title_label)
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("请输入文章标题")
        self.title_edit.setText(title)
        self.title_edit.setMaxLength(120)
        layout.addWidget(self.title_edit)

        body_row = QHBoxLayout()
        body_label = QLabel("英文正文")
        body_label.setObjectName("FieldLabel")
        body_row.addWidget(body_label)
        body_row.addStretch(1)
        self.stats_label = QLabel("")
        self.stats_label.setObjectName("CardHint")
        body_row.addWidget(self.stats_label)
        layout.addLayout(body_row)

        self.editor = QPlainTextEdit()
        self.editor.setObjectName("Editor")
        self.editor.setPlainText(body_text)
        self.editor.setTabChangesFocus(True)
        self.editor.setFont(theme.article_font(12.5))
        self.editor.setPlaceholderText("在这里输入英文正文，段落之间用空行分隔…")
        layout.addWidget(self.editor, 1)

        self.error_label = QLabel("")
        self.error_label.setObjectName("ErrorText")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        layout.addWidget(self.error_label)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        cancel_button = QPushButton("取消")
        cancel_button.setMinimumWidth(92)
        cancel_button.clicked.connect(self.reject)
        save_button = _make_button("保存修改", "PrimaryButton", "check", "#FFFFFF")
        save_button.setMinimumWidth(112)
        save_button.setDefault(True)
        save_button.clicked.connect(self.accept)
        button_row.addWidget(cancel_button)
        button_row.addWidget(save_button)
        layout.addLayout(button_row)

        self.editor.textChanged.connect(self._update_stats)
        self.title_edit.returnPressed.connect(self._focus_editor)
        save_shortcut = QShortcut(QKeySequence("Ctrl+Return"), self)
        save_shortcut.activated.connect(self.accept)
        self._update_stats()

    def _focus_editor(self) -> None:
        """在标题框回车后跳转到正文编辑框。"""
        self.editor.setFocus()

    def _update_stats(self) -> None:
        """实时更新词数与段落数。"""
        text = self.editor.toPlainText()
        paras = split_paragraphs(text)
        self.stats_label.setText(f"{word_count(text)} 词 · {len(paras)} 段")

    def _show_error(self, message: str) -> None:
        """显示校验错误。"""
        self.error_label.setText(message)
        self.error_label.show()

    def accept(self) -> None:
        """
        校验输入并保存结果。

        @author user-lwl
        @date 2026-12-17
        """
        title = " ".join(self.title_edit.text().split()).strip()
        if not title:
            self._show_error("请填写文章标题。")
            self.title_edit.setFocus()
            return
        text = self.editor.toPlainText()
        paragraphs = split_paragraphs(text)
        if not paragraphs:
            self._show_error("正文不能为空，请粘贴英文文章内容。")
            self.editor.setFocus()
            return
        if letter_count(" ".join(paragraphs)) < 10:
            self._show_error("正文中的英文内容过少，请检查文章是否完整。")
            self.editor.setFocus()
            return
        self.result_title = title[:120]
        self.result_paragraphs = paragraphs
        super().accept()


class ImportResultDialog(_SafeDialog):
    """展示批量导入结果（成功与失败清单）。"""

    def __init__(self, parent: QWidget | None, results: list[dict[str, Any]]):
        """
        初始化导入结果对话框。

        @param parent 父窗口
        @param results 导入结果列表，每项含 path、doc、error
        @author user-lwl
        @date 2026-12-17
        """
        super().__init__(parent)
        self.setWindowTitle("导入结果")
        self.setModal(True)
        self.resize(640, 440)
        self.setMinimumSize(520, 360)
        self.setWindowIcon(icons.brand_icon())

        success = [r for r in results if r.get("doc") is not None]
        failed = [r for r in results if r.get("doc") is None]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(12)

        title = QLabel("导入完成" if not failed else "部分文件未能导入")
        title.setObjectName("DialogTitle")
        layout.addWidget(title)
        summary = QLabel(f"成功导入 {len(success)} 篇，失败 {len(failed)} 个文件。")
        summary.setObjectName("DialogSubtitle")
        layout.addWidget(summary)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setObjectName("TransparentScroll")
        container = QWidget()
        rows = QVBoxLayout(container)
        rows.setContentsMargins(0, 0, 4, 0)
        rows.setSpacing(8)
        for item in results:
            card = QFrame()
            card.setObjectName("Card")
            card_layout = QHBoxLayout(card)
            card_layout.setContentsMargins(12, 10, 12, 10)
            card_layout.setSpacing(10)
            path = Path(str(item.get("path") or ""))
            doc = item.get("doc")
            mark = QLabel("✓" if doc is not None else "!")
            mark.setAlignment(Qt.AlignCenter)
            mark.setFixedSize(26, 26)
            mark.setStyleSheet(
                "background:%s; color:%s; border-radius:13px; font-weight:800;"
                % ((theme.ACCENT_SOFT, theme.ACCENT) if doc is not None else (theme.DANGER_SOFT, theme.DANGER))
            )
            card_layout.addWidget(mark, 0, Qt.AlignTop)
            text_col = QVBoxLayout()
            text_col.setSpacing(2)
            name_label = QLabel(path.name)
            name_label.setStyleSheet("font-weight:700;")
            name_label.setWordWrap(True)
            detail_text = f"已导入：{doc.title}（{doc.word_count} 词）" if doc is not None else str(item.get("error") or "导入失败")
            detail_label = QLabel(detail_text)
            detail_label.setObjectName("CardHint")
            detail_label.setWordWrap(True)
            text_col.addWidget(name_label)
            text_col.addWidget(detail_label)
            card_layout.addLayout(text_col, 1)
            rows.addWidget(card)
        rows.addStretch(1)
        scroll.setWidget(container)
        layout.addWidget(scroll, 1)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        ok_button = _make_button("知道了", "PrimaryButton", "check", "#FFFFFF")
        ok_button.setMinimumWidth(104)
        ok_button.setDefault(True)
        ok_button.clicked.connect(self.accept)
        button_row.addWidget(ok_button)
        layout.addLayout(button_row)


class SettingsDialog(_SafeDialog):
    """设置对话框：字号、划词自动翻译、缓存与数据目录。"""

    def __init__(self, parent: QWidget | None, data: AppData):
        """
        初始化设置对话框。

        @param parent 父窗口
        @param data 应用数据对象
        @author user-lwl
        @date 2026-12-17
        """
        super().__init__(parent)
        self.data = data
        self.setWindowTitle("设置")
        self.setModal(True)
        self.resize(660, 720)
        self.setMinimumSize(520, 420)
        self.setWindowIcon(icons.brand_icon())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 20)
        layout.setSpacing(12)

        header = QLabel("设置")
        header.setObjectName("DialogTitle")
        layout.addWidget(header)

        # 卡片内容放入滚动区域：屏幕较矮时自动滚动，保证底部按钮不被任务栏遮挡
        scroll = QScrollArea()
        scroll.setObjectName("TransparentScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setMinimumHeight(160)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 4, 4)
        content_layout.setSpacing(14)

        # 阅读体验卡片
        read_card = QFrame()
        read_card.setObjectName("SettingsCard")
        read_layout = QVBoxLayout(read_card)
        read_layout.setContentsMargins(18, 16, 18, 16)
        read_layout.setSpacing(12)
        read_title = QLabel("阅读体验")
        read_title.setObjectName("CardTitle")
        read_layout.addWidget(read_title)

        size_row = QHBoxLayout()
        size_label = QLabel("文章正文字号")
        size_label.setObjectName("FieldLabel")
        size_row.addWidget(size_label)
        size_row.addStretch(1)
        self.size_spin = QSpinBox()
        self.size_spin.setRange(MIN_FONT_SIZE, MAX_FONT_SIZE)
        self.size_spin.setValue(int(data.settings.get("article_font_size", 21)))
        self.size_spin.setSuffix(" px")
        self.size_spin.valueChanged.connect(self._update_preview)
        size_row.addWidget(self.size_spin)
        read_layout.addLayout(size_row)

        self.preview_label = QLabel("Reading makes people wise.")
        self.preview_label.setFont(theme.article_font(15))
        self.preview_label.setStyleSheet(f"color:{theme.TEXT}; background:{theme.PAPER}; border:1px solid {theme.BORDER}; border-radius:8px; padding:10px 12px;")
        read_layout.addWidget(self.preview_label)
        size_hint = QLabel("也可以在阅读界面右上角点击 A- / A+ 调整字号，设置会自动保存。")
        size_hint.setObjectName("CardHint")
        size_hint.setWordWrap(True)
        read_layout.addWidget(size_hint)

        self.auto_check = QCheckBox("划词后自动查词 / 翻译")
        self.auto_check.setChecked(bool(data.settings.get("auto_lookup", True)))
        read_layout.addWidget(self.auto_check)
        auto_hint = QLabel("开启后，选中单词会立即显示词典释义；选中句子或段落会立即显示译文。关闭后可通过右键菜单手动查词或翻译。")
        auto_hint.setObjectName("CardHint")
        auto_hint.setWordWrap(True)
        read_layout.addWidget(auto_hint)
        content_layout.addWidget(read_card)

        # 翻译服务卡片
        translate_card = QFrame()
        translate_card.setObjectName("SettingsCard")
        translate_layout = QVBoxLayout(translate_card)
        translate_layout.setContentsMargins(18, 16, 18, 16)
        translate_layout.setSpacing(8)
        translate_title = QLabel("翻译服务")
        translate_title.setObjectName("CardTitle")
        translate_layout.addWidget(translate_title)

        self.translate_group = QButtonGroup(self)
        self.offline_radio = QRadioButton("离线翻译（推荐，无需网络）")
        self.online_radio = QRadioButton("在线翻译（需要网络连接，失败时自动回退离线）")
        self.translate_group.addButton(self.offline_radio)
        self.translate_group.addButton(self.online_radio)
        if str(data.settings.get("translation_mode", "offline")).strip().lower() == "online":
            self.online_radio.setChecked(True)
        else:
            self.offline_radio.setChecked(True)
        translate_layout.addWidget(self.offline_radio)
        translate_layout.addWidget(self.online_radio)
        translate_hint = QLabel(
            "离线翻译使用内置 OPUS-MT 英中模型在本机完成，不发起任何网络请求；"
            "在线翻译通过网络调用 MyMemory 公共翻译接口，网络不可用时会自动切换为离线翻译。"
            "该设置对句子翻译、划词翻译与全文翻译生效。"
        )
        translate_hint.setObjectName("CardHint")
        translate_hint.setWordWrap(True)
        translate_layout.addWidget(translate_hint)
        content_layout.addWidget(translate_card)

        # 数据与缓存卡片
        data_card = QFrame()
        data_card.setObjectName("SettingsCard")
        data_layout = QVBoxLayout(data_card)
        data_layout.setContentsMargins(18, 16, 18, 16)
        data_layout.setSpacing(10)
        data_title = QLabel("数据与缓存")
        data_title.setObjectName("CardTitle")
        data_layout.addWidget(data_title)

        path_caption = QLabel("数据保存位置（我的文章、生词本、设置）")
        path_caption.setObjectName("FieldLabel")
        data_layout.addWidget(path_caption)
        path_value = QLabel(str(data.data_dir))
        path_value.setWordWrap(True)
        path_value.setTextInteractionFlags(Qt.TextSelectableByMouse)
        path_value.setStyleSheet(f"color:{theme.TEXT_SECONDARY}; font-size:9pt;")
        data_layout.addWidget(path_value)

        cache_hint = QLabel("翻译缓存用于避免重复翻译相同句子，最多保留 3000 条。清除缓存不会影响我的文章和生词本。")
        cache_hint.setObjectName("CardHint")
        cache_hint.setWordWrap(True)
        data_layout.addWidget(cache_hint)

        action_row = QHBoxLayout()
        open_button = _make_button("打开数据目录", "SecondaryButton", "folder", theme.ACCENT)
        open_button.clicked.connect(self._open_data_dir)
        clear_button = _make_button("清除翻译缓存", "SecondaryButton", "trash", theme.DANGER)
        clear_button.clicked.connect(self._clear_cache)
        action_row.addWidget(open_button)
        action_row.addWidget(clear_button)
        action_row.addStretch(1)
        data_layout.addLayout(action_row)
        content_layout.addWidget(data_card)

        banner = QLabel(
            "服务说明：查词使用内置离线词典（ECDICT 精简版，约 6.2 万词条，未收录词会给出提示）；"
            "句子与全文翻译支持离线 / 在线两种方式，默认使用本地离线翻译引擎，可在上方“翻译服务”中切换；"
            "在线翻译通过 MyMemory 公共接口完成。软件不内置受版权保护的试题或译文内容，支持导入自己的文章。"
        )
        banner.setObjectName("InfoBanner")
        banner.setWordWrap(True)
        content_layout.addWidget(banner)
        content_layout.addStretch(1)
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        cancel_button = QPushButton("取消")
        cancel_button.setMinimumWidth(92)
        cancel_button.clicked.connect(self.reject)
        save_button = _make_button("保存设置", "PrimaryButton", "check", "#FFFFFF")
        save_button.setMinimumWidth(112)
        save_button.setDefault(True)
        save_button.clicked.connect(self._save)
        button_row.addWidget(cancel_button)
        button_row.addWidget(save_button)
        layout.addLayout(button_row)
        self._update_preview(self.size_spin.value())

    def _update_preview(self, size: int) -> None:
        """更新字号预览。"""
        self.preview_label.setFont(theme.article_font(max(9.0, size * 0.72)))

    def _open_data_dir(self) -> None:
        """在文件管理器中打开数据目录。"""
        try:
            self.data.data_dir.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.data.data_dir)))
        except Exception:
            QMessageBox.warning(self, "打开失败", "无法打开数据目录，请手动访问上方显示的路径。")

    def _clear_cache(self) -> None:
        """确认后清除翻译缓存。"""
        answer = QMessageBox.question(
            self,
            "清除翻译缓存",
            "确定要清除全部翻译缓存吗？已收藏的生词和我的文章不会受影响。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer == QMessageBox.Yes:
            self.data.cache.clear()
            QMessageBox.information(self, "已清除", "翻译缓存已清除。")

    def _save(self) -> None:
        """保存设置。"""
        self.data.settings.update(
            article_font_size=int(self.size_spin.value()),
            auto_lookup=bool(self.auto_check.isChecked()),
            translation_mode="online" if self.online_radio.isChecked() else "offline",
        )
        super().accept()


class AboutDialog(_SafeDialog):
    """关于对话框：软件信息、作者信息与版权声明。"""

    def __init__(self, parent: QWidget | None, data: AppData):
        """
        初始化关于对话框。

        @param parent 父窗口
        @param data 应用数据对象（保留参数以兼容调用方）
        @author user-lwl
        @date 2026-12-17
        """
        super().__init__(parent)
        self.data = data
        self.setWindowTitle("关于 ReadTrans")
        self.setModal(True)
        self.resize(640, 520)
        self.setMinimumSize(540, 440)
        self.setWindowIcon(icons.brand_icon())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 22)
        layout.setSpacing(12)

        # 品牌区
        brand_row = QHBoxLayout()
        brand_row.setSpacing(14)
        logo = QLabel()
        logo.setPixmap(icons.brand_pixmap(56))
        logo.setFixedSize(56, 56)
        brand_row.addWidget(logo, 0, Qt.AlignTop)
        brand_col = QVBoxLayout()
        brand_col.setSpacing(2)
        name = QLabel(f"{APP_NAME} 英语精读")
        name.setObjectName("DialogTitle")
        brand_col.addWidget(name)
        tagline = QLabel(f"版本 {__version__}  ·  英语精读与翻译 · 划词查词 · 句段与全文翻译")
        tagline.setObjectName("DialogSubtitle")
        tagline.setWordWrap(True)
        brand_col.addWidget(tagline)
        brand_row.addLayout(brand_col, 1)
        layout.addLayout(brand_row)

        intro = QLabel(
            "一款面向英语学习者的桌面精读工具：支持导入自己的文章（TXT / Markdown / DOCX / DOC / PDF），"
            "左侧按目录整理文章，中间专注阅读，右侧划词即查、选中即译、一键生成中文全文译文。"
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(f"color:{theme.TEXT_SECONDARY}; line-height:155%;")
        layout.addWidget(intro)

        # 作者信息卡片
        author_card = QFrame()
        author_card.setObjectName("SettingsCard")
        author_layout = QVBoxLayout(author_card)
        author_layout.setContentsMargins(16, 13, 16, 13)
        author_layout.setSpacing(5)
        author_title = QLabel("作者信息")
        author_title.setObjectName("CardTitle")
        author_layout.addWidget(author_title)
        link_style = f"color:{theme.ACCENT}; text-decoration:none; font-weight:600;"
        author_text = QLabel(
            f'<div style="line-height:160%;">'
            f'<span style="color:{theme.TEXT_SECONDARY};">作者：</span>{__author__}<br/>'
            f'<span style="color:{theme.TEXT_SECONDARY};">主页：</span><a style="{link_style}" href="{__author_url__}">{__author_url__}</a><br/>'
            f'<span style="color:{theme.TEXT_SECONDARY};">GitHub：</span><a style="{link_style}" href="{__github_url__}">{__github_url__}</a>'
            f"</div>"
        )
        author_text.setTextFormat(Qt.RichText)
        author_text.setTextInteractionFlags(Qt.TextBrowserInteraction)
        author_text.setOpenExternalLinks(True)
        author_layout.addWidget(author_text)
        layout.addWidget(author_card)

        # 版权与许可概要，完整第三方声明见 THIRD_PARTY_NOTICES.md
        disclaimer = QLabel(
            "本软件不内置任何受版权保护的试题或译文内容；如需按年份目录浏览文章，请自行准备并合法使用本地文章库数据。"
            "查词使用内置离线词典（ECDICT，MIT）；翻译默认由本地离线引擎完成，如选择在线翻译则需联网调用 MyMemory 公共接口。"
            "软件按 GPL-3.0 开源，第三方组件来源与许可详见“第三方许可”与 THIRD_PARTY_NOTICES.md。翻译结果仅供参考，请结合语境理解。"
        )
        disclaimer.setObjectName("InfoBanner")
        disclaimer.setWordWrap(True)
        layout.addWidget(disclaimer)
        layout.addStretch(1)

        footer_row = QHBoxLayout()
        copyright_label = QLabel(__copyright__)
        copyright_label.setObjectName("CopyrightLabel")
        footer_row.addWidget(copyright_label)
        footer_row.addStretch(1)
        home_button = _make_button("访问主页", "SecondaryButton", "link", theme.ACCENT)
        home_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(__author_url__)))
        github_button = _make_button("GitHub", "SecondaryButton", "link", theme.ACCENT)
        github_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(__github_url__)))
        notices_button = _make_button("第三方许可", "SecondaryButton", "doc", theme.ACCENT)
        notices_button.clicked.connect(self._show_notices)
        close_button = _make_button("关闭", "PrimaryButton")
        close_button.setMinimumWidth(88)
        close_button.setDefault(True)
        close_button.clicked.connect(self.accept)
        footer_row.addWidget(home_button)
        footer_row.addWidget(github_button)
        footer_row.addWidget(notices_button)
        footer_row.addWidget(close_button)
        layout.addLayout(footer_row)

    def _show_notices(self) -> None:
        """
        读取随包分发的第三方许可声明并打开查看对话框。

        @author user-lwl
        @date 2026-12-18
        """
        try:
            text = notices_path().read_text(encoding="utf-8")
        except OSError:
            text = "未找到第三方许可声明文件，请访问项目仓库查看 THIRD_PARTY_NOTICES.md。"
        dialog = NoticesDialog(self, text)
        dialog.exec_()
