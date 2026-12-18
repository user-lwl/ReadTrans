# -*- coding: utf-8 -*-
"""
主窗口。

三栏布局：
- 左侧：品牌区、搜索、导入按钮、内置真题与我的文章树形目录；
- 中间：阅读工具栏与纸张风格的文章阅读区；
- 右侧：划词精读（词典 + 句段翻译）、全文译文、生词本三个面板。

实现划词即查、选中即译、内置参考译文优先、全文逐段翻译、多格式导入、
我的文章编辑/删除、生词本、设置与关于等功能，并适配不同分辨率与 DPI 缩放。

作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import re
import threading
from pathlib import Path
from typing import Any

from PyQt5.QtCore import QEvent, QPoint, QSize, Qt, QThreadPool, QTimer
from PyQt5.QtGui import QBrush, QColor, QKeySequence, QTextCharFormat, QTextCursor
from PyQt5.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QProgressDialog,
    QPushButton,
    QScrollArea,
    QShortcut,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTextBrowser,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import __copyright__
from ..dictionary import DictionaryResult, DictionaryService
from ..importers import FILE_DIALOG_FILTER, SUPPORTED_EXTENSIONS
from ..models import Article
from ..reference import ReferenceIndex
from ..storage import MAX_FONT_SIZE, MIN_FONT_SIZE, AppData
from ..textutil import (
    classify_selection,
    collapse_spaces,
    letter_count,
    normalize_apostrophes,
    paragraphs_to_text,
    short_text,
    split_paragraphs,
)
from ..translator import TRANSLATION_UNAVAILABLE_MESSAGE, TranslationService
from . import icons, theme
from .dialogs import AboutDialog, EditArticleDialog, ImportResultDialog, SettingsDialog
from .render import (
    apply_article_typography,
    apply_full_translation_typography,
    render_article_html,
    render_dictionary_html,
    render_full_translation_html,
    render_vocab_meaning_html,
)
from .widgets import ElidedLabel, EmptyState, FlowLayout
from .workers import (
    FullTranslationWorker,
    ImportWorker,
    TranslateWorker,
)

# 树节点数据角色
ROLE_DATA = Qt.UserRole
ROLE_PATH = Qt.UserRole + 1

# 右侧面板页签索引
TAB_STUDY = 0
TAB_FULL = 1
TAB_VOCAB = 2

# 默认文章字号（逻辑像素）
DEFAULT_FONT_PX = 21

# 考试分组展示名称与排序
EXAM_ORDER = ["en1", "en2", "old"]
SECTION_ORDER = ["partA", "partB"]

# 查词提示默认文案
DICT_EMPTY_HINT = "在文章中选中或双击单词，立即显示音标、释义和考试标签；也可以在上方输入单词查询。"
SENTENCE_EMPTY_HINT = "用鼠标拖选一个句子、短语或段落，松开后会自动显示中文译文；也可右键选区选择翻译。"


class MainWindow(QMainWindow):
    """ReadTrans 主窗口。"""

    def __init__(self, data: AppData):
        """
        初始化主窗口与全部服务。

        @param data 应用数据对象
        @author user-lwl
        @date 2026-12-17
        """
        super().__init__()
        self.data = data
        self.dictionary = DictionaryService(data.dict_path)
        self.translator = TranslationService(
            cache=data.cache,
            mode=str(data.settings.get("translation_mode", "offline")),
        )
        self.pool = QThreadPool.globalInstance()
        self._workers: set[Any] = set()

        # 阅读状态
        self.current_article: Article | None = None
        self.ref_index: ReferenceIndex | None = None
        self.font_px = DEFAULT_FONT_PX
        try:
            self.font_px = max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, int(data.settings.get("article_font_size", DEFAULT_FONT_PX))))
        except (TypeError, ValueError):
            self.font_px = DEFAULT_FONT_PX
        self.auto_lookup = bool(data.settings.get("auto_lookup", True))
        self._left_visible = bool(data.settings.get("left_panel_visible", True))
        self._right_visible = bool(data.settings.get("right_panel_visible", True))
        self._loading_article = False
        self._tree_guard = False
        self._import_dir = str(data.settings.get("last_import_dir", "") or "")
        self._active_import_progress: QProgressDialog | None = None
        self._current_tab = TAB_STUDY

        # 划词查询状态
        self.article_token = 0
        self.dict_generation = 0
        self.trans_generation = 0
        self.current_dict_result: DictionaryResult | None = None
        self._dict_word_key = ""
        self._dict_context = ""
        self._last_translation_text = ""
        self._last_translation_zh = ""
        self._last_translation_provider = ""
        self._last_translation_cached = False
        # 最近一次触发选区的来源（browser 正文 / title 文章标题）
        self._selection_source = "browser"

        # 全文翻译状态
        self.full_generation = 0
        self.full_article_id = ""
        self.full_paragraphs: list[str | None] = []
        self.full_sources: list[str] = []
        self.full_loading = False
        self.full_error = ""
        self.full_done_count = 0
        self.full_total_pending = 0
        self.full_cancel_event: threading.Event | None = None
        # 标题译文状态（独立于段落计数；None 未翻译，"" 表示无需翻译）
        self.full_title_generation = 0
        self.full_title_zh: str | None = None
        self.full_title_source = ""
        self.full_title_loading = False
        self.full_title_error = ""
        self.full_title_cancel_event: threading.Event | None = None
        # 全文译文段落与正文段落的联动高亮状态
        self._linked_para_index = -1
        self._full_block_to_para: dict[int, int] = {}
        self._full_para_to_block: dict[int, int] = {}

        # 树节点引用
        self._tree_items_by_article: dict[str, QTreeWidgetItem] = {}
        self._builtin_root: QTreeWidgetItem | None = None
        self._my_root: QTreeWidgetItem | None = None
        self._year_items: list[QTreeWidgetItem] = []

        self.setWindowTitle("ReadTrans 英语精读")
        self.setWindowIcon(icons.brand_icon())
        self.setMinimumSize(940, 620)
        self.setAcceptDrops(True)

        self._build_ui()
        self._connect_shortcuts()
        self._apply_initial_geometry()
        self._refresh_tree()
        self._refresh_vocab_page()
        self._update_vocab_badge()
        self._apply_panel_visibility(initial=True)
        self._initial_select()
        self._update_center_margins()
        self._update_dict_word_ui()
        self._set_right_tab(TAB_STUDY)
        QTimer.singleShot(0, self._apply_splitter_sizes)

    # ------------------------------------------------------------------
    # 界面构建
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        """
        构建三栏主界面。

        @author user-lwl
        @date 2026-12-17
        """
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setHandleWidth(6)
        self.splitter.setChildrenCollapsible(False)
        root_layout.addWidget(self.splitter)

        self.sidebar = self._build_sidebar()
        self.center_pane = self._build_center()
        self.right_panel = self._build_right_panel()

        self.splitter.addWidget(self.sidebar)
        self.splitter.addWidget(self.center_pane)
        self.splitter.addWidget(self.right_panel)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        for index in range(3):
            self.splitter.setCollapsible(index, False)
        self.splitter.splitterMoved.connect(self._on_splitter_moved)

        self.center_pane.installEventFilter(self)

        # 全局 Toast 提示
        self.toast = QLabel(self)
        self.toast.setObjectName("Toast")
        self.toast.setAlignment(Qt.AlignCenter)
        self.toast.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.toast.hide()
        self.toast_timer = QTimer(self)
        self.toast_timer.setSingleShot(True)
        self.toast_timer.timeout.connect(self.toast.hide)

    def _build_sidebar(self) -> QFrame:
        """
        构建左侧目录栏。

        @return 左侧栏容器
        @author user-lwl
        @date 2026-12-17
        """
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setMinimumWidth(206)
        sidebar.setMaximumWidth(340)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(14, 16, 12, 10)
        layout.setSpacing(10)

        # 品牌区
        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(icons.brand_pixmap(42))
        logo.setFixedSize(42, 42)
        brand_row.addWidget(logo)
        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        title = QLabel("ReadTrans")
        title.setObjectName("BrandTitle")
        subtitle = QLabel("英语精读 · 划词翻译")
        subtitle.setObjectName("BrandSubtitle")
        brand_text.addWidget(title)
        brand_text.addWidget(subtitle)
        brand_row.addLayout(brand_text, 1)
        layout.addLayout(brand_row)

        # 搜索框
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("SearchInput")
        self.search_edit.setPlaceholderText("搜索年份、篇目或我的文章…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.addAction(icons.get_icon("search", theme.TEXT_MUTED, 16), QLineEdit.LeadingPosition)
        self.search_edit.setToolTip("按年份、英语一/二、篇目标题快速筛选（Ctrl+F）")
        self.search_edit.textChanged.connect(self._filter_tree)
        layout.addWidget(self.search_edit)

        # 导入按钮（菜单中的“导入文章”入口）
        self.import_btn = QPushButton("  导入文章")
        self.import_btn.setObjectName("ImportButton")
        self.import_btn.setIcon(icons.get_icon("upload", theme.ACCENT, 17))
        self.import_btn.setIconSize(QSize(17, 17))
        self.import_btn.setCursor(Qt.PointingHandCursor)
        self.import_btn.setToolTip("导入 TXT、Markdown、DOCX、DOC、PDF 格式的英语文章（Ctrl+O）")
        self.import_btn.clicked.connect(self._import_articles)
        layout.addWidget(self.import_btn)

        # 目录标题
        catalog_row = QHBoxLayout()
        catalog_row.setContentsMargins(2, 2, 2, 0)
        catalog_label = QLabel("文章目录")
        catalog_label.setObjectName("SidebarSectionLabel")
        catalog_row.addWidget(catalog_label)
        catalog_row.addStretch(1)
        read_only_hint = QLabel("内置文章只读")
        read_only_hint.setObjectName("CopyrightLabel")
        catalog_row.addWidget(read_only_hint)
        layout.addLayout(catalog_row)

        # 树形目录
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.setUniformRowHeights(True)
        self.tree.setAnimated(False)
        self.tree.setExpandsOnDoubleClick(True)
        self.tree.setSelectionMode(QTreeWidget.SingleSelection)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tree.setTextElideMode(Qt.ElideRight)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_tree_context_menu)
        self.tree.currentItemChanged.connect(self._on_tree_current_changed)
        self.tree.setFocusPolicy(Qt.StrongFocus)
        layout.addWidget(self.tree, 1)

        # 底部区域
        footer = QFrame()
        footer.setObjectName("SidebarFooter")
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(0, 9, 0, 0)
        footer_layout.setSpacing(4)
        footer_buttons = QHBoxLayout()
        footer_buttons.setSpacing(2)
        self.settings_btn = QPushButton(" 设置")
        self.settings_btn.setObjectName("GhostButton")
        self.settings_btn.setIcon(icons.get_icon("settings", theme.TEXT_SECONDARY, 16))
        self.settings_btn.setIconSize(QSize(16, 16))
        self.settings_btn.setCursor(Qt.PointingHandCursor)
        self.settings_btn.setToolTip("字号、划词翻译、离线/在线翻译方式、缓存与数据目录")
        self.settings_btn.clicked.connect(self._open_settings)
        self.about_btn = QPushButton(" 关于")
        self.about_btn.setObjectName("GhostButton")
        self.about_btn.setIcon(icons.get_icon("info", theme.TEXT_SECONDARY, 16))
        self.about_btn.setIconSize(QSize(16, 16))
        self.about_btn.setCursor(Qt.PointingHandCursor)
        self.about_btn.setToolTip("软件信息、作者与数据来源")
        self.about_btn.clicked.connect(self._open_about)
        footer_buttons.addWidget(self.settings_btn)
        footer_buttons.addWidget(self.about_btn)
        footer_buttons.addStretch(1)
        footer_layout.addLayout(footer_buttons)
        copyright_label = QLabel(__copyright__)
        copyright_label.setObjectName("CopyrightLabel")
        footer_layout.addWidget(copyright_label)
        layout.addWidget(footer)
        return sidebar

    def _build_center(self) -> QWidget:
        """
        构建中间阅读区。

        @return 中间栏容器
        @author user-lwl
        @date 2026-12-17
        """
        center = QWidget()
        center.setObjectName("CenterPane")
        self.center_layout = QVBoxLayout(center)
        self.center_layout.setContentsMargins(18, 12, 18, 16)
        self.center_layout.setSpacing(10)

        # 顶部工具栏
        topbar = QWidget()
        topbar.setObjectName("TopBar")
        top_layout = QHBoxLayout(topbar)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.setSpacing(6)

        self.sidebar_toggle = QPushButton()
        self.sidebar_toggle.setObjectName("IconButton")
        self.sidebar_toggle.setIcon(icons.get_toggle_icon("sidebar", 19))
        self.sidebar_toggle.setIconSize(QSize(19, 19))
        self.sidebar_toggle.setCheckable(True)
        self.sidebar_toggle.setChecked(True)
        self.sidebar_toggle.setFixedSize(34, 34)
        self.sidebar_toggle.setCursor(Qt.PointingHandCursor)
        self.sidebar_toggle.setToolTip("显示 / 隐藏文章目录（Ctrl+B）")
        self.sidebar_toggle.clicked.connect(lambda: self._set_left_panel_visible(not self._left_visible))
        top_layout.addWidget(self.sidebar_toggle)

        self.breadcrumb = ElidedLabel("", mode=Qt.ElideMiddle)
        self.breadcrumb.setObjectName("Breadcrumb")
        top_layout.addWidget(self.breadcrumb, 1)

        self.font_dec_btn = QPushButton("A-")
        self.font_dec_btn.setObjectName("IconButton")
        self.font_dec_btn.setFont(theme.article_font(9.5, bold=True))
        self.font_dec_btn.setFixedSize(34, 34)
        self.font_dec_btn.setCursor(Qt.PointingHandCursor)
        self.font_dec_btn.setToolTip("减小文章字号（Ctrl+-）")
        self.font_dec_btn.clicked.connect(lambda: self._change_font_size(-1))
        top_layout.addWidget(self.font_dec_btn)

        self.font_label = QLabel(str(self.font_px))
        self.font_label.setAlignment(Qt.AlignCenter)
        self.font_label.setMinimumWidth(26)
        self.font_label.setStyleSheet(f"color:{theme.TEXT_MUTED}; font-size:9pt; font-weight:600;")
        self.font_label.setToolTip("当前文章字号")
        top_layout.addWidget(self.font_label)

        self.font_inc_btn = QPushButton("A+")
        self.font_inc_btn.setObjectName("IconButton")
        self.font_inc_btn.setFont(theme.article_font(9.5, bold=True))
        self.font_inc_btn.setFixedSize(34, 34)
        self.font_inc_btn.setCursor(Qt.PointingHandCursor)
        self.font_inc_btn.setToolTip("增大文章字号（Ctrl++）")
        self.font_inc_btn.clicked.connect(lambda: self._change_font_size(1))
        top_layout.addWidget(self.font_inc_btn)

        self.panel_toggle = QPushButton()
        self.panel_toggle.setObjectName("IconButton")
        self.panel_toggle.setIcon(icons.get_toggle_icon("panel_right", 19))
        self.panel_toggle.setIconSize(QSize(19, 19))
        self.panel_toggle.setCheckable(True)
        self.panel_toggle.setChecked(True)
        self.panel_toggle.setFixedSize(34, 34)
        self.panel_toggle.setCursor(Qt.PointingHandCursor)
        self.panel_toggle.setToolTip("显示 / 隐藏右侧精读面板（Ctrl+J）")
        self.panel_toggle.clicked.connect(lambda: self._set_right_panel_visible(not self._right_visible))
        top_layout.addWidget(self.panel_toggle)
        self.center_layout.addWidget(topbar)

        # 纸张风格文章卡片
        self.paper_card = QFrame()
        self.paper_card.setObjectName("PaperCard")
        self.paper_card.setMaximumWidth(1040)
        paper_layout = QVBoxLayout(self.paper_card)
        paper_layout.setContentsMargins(28, 20, 24, 10)
        paper_layout.setSpacing(0)

        self.article_header_bar = QWidget()
        header_row = QHBoxLayout(self.article_header_bar)
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(8)
        self.location_chip = QLabel("")
        self.location_chip.setObjectName("LocationChip")
        self.location_chip.setWordWrap(False)
        self.location_chip.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        header_row.addWidget(self.location_chip, 0)

        self.badge_label = QLabel("内置文章 · 只读")
        self.badge_label.setObjectName("BuiltinBadge")
        self.badge_label.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        header_row.addWidget(self.badge_label)

        header_row.addStretch(1)

        self.edit_btn = QPushButton(" 编辑")
        self.edit_btn.setObjectName("SecondaryButton")
        self.edit_btn.setIcon(icons.get_icon("edit", theme.ACCENT_DARK, 14))
        self.edit_btn.setIconSize(QSize(14, 14))
        self.edit_btn.setCursor(Qt.PointingHandCursor)
        self.edit_btn.setToolTip("编辑标题与正文")
        self.edit_btn.clicked.connect(self._edit_current_article)
        header_row.addWidget(self.edit_btn)

        self.delete_btn = QPushButton(" 删除")
        self.delete_btn.setObjectName("DangerOutlineButton")
        self.delete_btn.setIcon(icons.get_icon("trash", theme.DANGER, 14))
        self.delete_btn.setIconSize(QSize(14, 14))
        self.delete_btn.setCursor(Qt.PointingHandCursor)
        self.delete_btn.setToolTip("从“我的文章”中删除本篇文章")
        self.delete_btn.clicked.connect(self._delete_current_article)
        header_row.addWidget(self.delete_btn)
        paper_layout.addWidget(self.article_header_bar)

        self.article_title = QLabel("")
        self.article_title.setObjectName("ArticleTitle")
        self.article_title.setWordWrap(True)
        self.article_title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.article_title.setFont(theme.article_font(18, bold=True))
        self.article_title.setStyleSheet(f"color:{theme.TEXT};")
        self.article_title.setContentsMargins(0, 10, 0, 4)
        self.article_title.setContextMenuPolicy(Qt.CustomContextMenu)
        self.article_title.customContextMenuRequested.connect(self._on_title_context_menu)
        self.article_title.installEventFilter(self)
        paper_layout.addWidget(self.article_title)

        self.article_meta = QLabel("")
        self.article_meta.setObjectName("ArticleMeta")
        self.article_meta.setWordWrap(True)
        self.article_meta.setContentsMargins(0, 0, 0, 12)
        paper_layout.addWidget(self.article_meta)

        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet(f"background:{theme.BORDER}; border:none;")
        self.article_divider = divider
        paper_layout.addWidget(divider)

        self.browser = QTextBrowser()
        self.browser.setObjectName("ArticleBrowser")
        self.browser.setFrameShape(QFrame.NoFrame)
        self.browser.setReadOnly(True)
        self.browser.setOpenExternalLinks(False)
        self.browser.setAcceptDrops(False)
        self.browser.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.browser.setContextMenuPolicy(Qt.CustomContextMenu)
        self.browser.customContextMenuRequested.connect(self._on_browser_context_menu)
        self.browser.selectionChanged.connect(self._on_selection_changed)
        self.browser.setMinimumHeight(180)
        self.browser.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        paper_layout.addWidget(self.browser, 1)

        # 启动未选择文章时的空状态引导
        self.article_empty = EmptyState(
            "文",
            "选择一篇文章开始阅读",
            "从左侧“内置文章”或“我的文章”中选择一篇文章开始精读；也可以点击“导入文章”或把文件直接拖入窗口。",
            "EmptyGlyph",
        )
        self.article_empty.hide()
        paper_layout.addWidget(self.article_empty, 1)

        self.center_layout.addWidget(self.paper_card, 1)
        self.sel_timer = QTimer(self)
        self.sel_timer.setSingleShot(True)
        self.sel_timer.timeout.connect(self._process_selection)
        return center

    def _build_right_panel(self) -> QFrame:
        """
        构建右侧精读面板（划词精读 / 全文译文 / 生词本）。

        @return 右侧面板容器
        @author user-lwl
        @date 2026-12-17
        """
        panel = QFrame()
        panel.setObjectName("RightPanel")
        panel.setMinimumWidth(304)
        panel.setMaximumWidth(480)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 12, 10, 12)
        layout.setSpacing(10)

        # 分段切换栏
        segment_bar = QFrame()
        segment_bar.setObjectName("SegmentedBar")
        seg_layout = QHBoxLayout(segment_bar)
        seg_layout.setContentsMargins(4, 4, 4, 4)
        seg_layout.setSpacing(2)
        self.tab_buttons: list[QPushButton] = []
        for index, text in enumerate(("划词精读", "全文译文", "生词本")):
            button = QPushButton(text)
            button.setObjectName("SegmentButton")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            button.clicked.connect(lambda checked=False, i=index: self._set_right_tab(i))
            seg_layout.addWidget(button, 1)
            self.tab_buttons.append(button)
        layout.addWidget(segment_bar)

        self.right_stack = QStackedWidget()
        self.right_stack.addWidget(self._build_study_page())
        self.right_stack.addWidget(self._build_full_page())
        self.right_stack.addWidget(self._build_vocab_page())
        layout.addWidget(self.right_stack, 1)
        return panel

    def _build_study_page(self) -> QWidget:
        """
        构建“划词精读”页：查词输入、词典卡片、句段翻译卡片。

        @return 页面组件
        @author user-lwl
        @date 2026-12-17
        """
        scroll = QScrollArea()
        scroll.setObjectName("TransparentScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        inner_layout = QVBoxLayout(inner)
        inner_layout.setContentsMargins(0, 0, 4, 8)
        inner_layout.setSpacing(10)

        # 手动查词/翻译输入框
        search_row = QHBoxLayout()
        search_row.setSpacing(6)
        self.word_input = QLineEdit()
        self.word_input.setPlaceholderText("输入单词或句子，回车查询…")
        self.word_input.setClearButtonEnabled(True)
        self.word_input.addAction(icons.get_icon("search", theme.TEXT_MUTED, 16), QLineEdit.LeadingPosition)
        self.word_input.setToolTip("输入单词查询词典；输入句子或短语进行翻译")
        self.word_input.returnPressed.connect(self._on_manual_lookup)
        search_row.addWidget(self.word_input, 1)
        self.lookup_btn = QPushButton("查询")
        self.lookup_btn.setObjectName("SecondaryButton")
        self.lookup_btn.setCursor(Qt.PointingHandCursor)
        self.lookup_btn.clicked.connect(self._on_manual_lookup)
        search_row.addWidget(self.lookup_btn)
        inner_layout.addLayout(search_row)

        # 词典卡片
        dict_card = QFrame()
        dict_card.setObjectName("Card")
        dict_layout = QVBoxLayout(dict_card)
        dict_layout.setContentsMargins(15, 13, 15, 14)
        dict_layout.setSpacing(8)
        dict_header = QHBoxLayout()
        dict_title = QLabel("词典释义")
        dict_title.setObjectName("CardTitle")
        dict_header.addWidget(dict_title)
        dict_header.addStretch(1)
        self.dict_source_badge = QLabel("离线词典")
        self.dict_source_badge.setObjectName("SourceBadge")
        self.dict_source_badge.hide()
        dict_header.addWidget(self.dict_source_badge)
        dict_layout.addLayout(dict_header)

        self.dict_empty = EmptyState("Aa", "划词即查", DICT_EMPTY_HINT, "EmptyGlyph")
        dict_layout.addWidget(self.dict_empty)

        self.dict_content = QWidget()
        dc_layout = QVBoxLayout(self.dict_content)
        dc_layout.setContentsMargins(0, 0, 0, 0)
        dc_layout.setSpacing(5)
        self.dict_word = QLabel("")
        self.dict_word.setObjectName("DictWord")
        self.dict_word.setWordWrap(True)
        self.dict_word.setTextInteractionFlags(Qt.TextSelectableByMouse)
        dc_layout.addWidget(self.dict_word)
        self.dict_phonetic = QLabel("")
        self.dict_phonetic.setObjectName("DictPhonetic")
        self.dict_phonetic.setWordWrap(True)
        self.dict_phonetic.setTextInteractionFlags(Qt.TextSelectableByMouse)
        dc_layout.addWidget(self.dict_phonetic)
        self.dict_base_label = QLabel("")
        self.dict_base_label.setObjectName("CardHint")
        self.dict_base_label.hide()
        dc_layout.addWidget(self.dict_base_label)
        self.dict_tags_widget = QWidget()
        self.dict_tags_layout = FlowLayout(self.dict_tags_widget, margin=0, h_spacing=6, v_spacing=6)
        self.dict_tags_widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        dc_layout.addWidget(self.dict_tags_widget)
        self.dict_meaning = QLabel("")
        self.dict_meaning.setWordWrap(True)
        self.dict_meaning.setTextFormat(Qt.RichText)
        self.dict_meaning.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.dict_meaning.setStyleSheet(f"color:{theme.TEXT};")
        dc_layout.addWidget(self.dict_meaning)
        vocab_row = QHBoxLayout()
        vocab_row.setContentsMargins(0, 4, 0, 0)
        self.add_vocab_btn = QPushButton(" 加入生词本")
        self.add_vocab_btn.setObjectName("SecondaryButton")
        self.add_vocab_btn.setIcon(icons.get_icon("plus", theme.ACCENT_DARK, 15))
        self.add_vocab_btn.setIconSize(QSize(15, 15))
        self.add_vocab_btn.setCursor(Qt.PointingHandCursor)
        self.add_vocab_btn.clicked.connect(self._toggle_vocab)
        vocab_row.addWidget(self.add_vocab_btn)
        vocab_row.addStretch(1)
        dc_layout.addLayout(vocab_row)
        self.dict_content.hide()
        dict_layout.addWidget(self.dict_content)
        inner_layout.addWidget(dict_card)

        # 句段翻译卡片
        sentence_card = QFrame()
        sentence_card.setObjectName("Card")
        sentence_layout = QVBoxLayout(sentence_card)
        sentence_layout.setContentsMargins(15, 13, 15, 14)
        sentence_layout.setSpacing(8)
        sentence_header = QHBoxLayout()
        sentence_title = QLabel("句段翻译")
        sentence_title.setObjectName("CardTitle")
        sentence_header.addWidget(sentence_title)
        sentence_header.addStretch(1)
        self.sentence_badge = QLabel("参考译文")
        self.sentence_badge.setObjectName("SourceBadge")
        self.sentence_badge.hide()
        sentence_header.addWidget(self.sentence_badge)
        self.copy_translation_btn = QPushButton(" 复制")
        self.copy_translation_btn.setObjectName("GhostButton")
        self.copy_translation_btn.setIcon(icons.get_icon("copy", theme.TEXT_SECONDARY, 14))
        self.copy_translation_btn.setIconSize(QSize(14, 14))
        self.copy_translation_btn.setCursor(Qt.PointingHandCursor)
        self.copy_translation_btn.setEnabled(False)
        self.copy_translation_btn.setToolTip("复制译文")
        self.copy_translation_btn.clicked.connect(self._copy_translation)
        sentence_header.addWidget(self.copy_translation_btn)
        sentence_layout.addLayout(sentence_header)

        self.sentence_empty = EmptyState("译", "选中即译", SENTENCE_EMPTY_HINT, "EmptyGlyphGold")
        sentence_layout.addWidget(self.sentence_empty)

        # 翻译中状态
        self.sentence_loading = QWidget()
        sl_layout = QVBoxLayout(self.sentence_loading)
        sl_layout.setContentsMargins(0, 0, 0, 0)
        sl_layout.setSpacing(8)
        self.sentence_loading_source = QLabel("")
        self.sentence_loading_source.setObjectName("SentenceSource")
        self.sentence_loading_source.setWordWrap(True)
        self.sentence_loading_source.setFont(theme.article_font(11))
        sl_layout.addWidget(self.sentence_loading_source)
        loading_row = QHBoxLayout()
        loading_row.setSpacing(8)
        loading_text = QLabel("正在翻译…")
        loading_text.setObjectName("CardHint")
        loading_row.addWidget(loading_text)
        loading_bar = QProgressBar()
        loading_bar.setRange(0, 0)
        loading_bar.setTextVisible(False)
        loading_bar.setFixedWidth(86)
        loading_row.addWidget(loading_bar)
        loading_row.addStretch(1)
        sl_layout.addLayout(loading_row)
        self.sentence_loading.hide()
        sentence_layout.addWidget(self.sentence_loading)

        # 翻译结果状态
        self.sentence_result = QWidget()
        sr_layout = QVBoxLayout(self.sentence_result)
        sr_layout.setContentsMargins(0, 0, 0, 0)
        sr_layout.setSpacing(9)
        self.sentence_source = QLabel("")
        self.sentence_source.setObjectName("SentenceSource")
        self.sentence_source.setWordWrap(True)
        self.sentence_source.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.sentence_source.setFont(theme.article_font(11))
        sr_layout.addWidget(self.sentence_source)
        self.sentence_trans = QLabel("")
        self.sentence_trans.setObjectName("SentenceTranslation")
        self.sentence_trans.setWordWrap(True)
        self.sentence_trans.setTextFormat(Qt.PlainText)
        self.sentence_trans.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.sentence_trans.setFont(theme.ui_font(11.5))
        self.sentence_trans.setStyleSheet(f"color:{theme.TEXT};")
        sr_layout.addWidget(self.sentence_trans)
        self.sentence_error = QLabel("")
        self.sentence_error.setObjectName("ErrorText")
        self.sentence_error.setWordWrap(True)
        self.sentence_error.hide()
        sr_layout.addWidget(self.sentence_error)
        retry_row = QHBoxLayout()
        retry_row.setContentsMargins(0, 0, 0, 0)
        self.retry_translate_btn = QPushButton("重新翻译")
        self.retry_translate_btn.setObjectName("LinkButton")
        self.retry_translate_btn.setCursor(Qt.PointingHandCursor)
        self.retry_translate_btn.clicked.connect(self._retry_translate)
        retry_row.addWidget(self.retry_translate_btn)
        retry_row.addStretch(1)
        self.retry_row_widget = QWidget()
        self.retry_row_widget.setLayout(retry_row)
        self.retry_row_widget.hide()
        sr_layout.addWidget(self.retry_row_widget)
        self.sentence_result.hide()
        sentence_layout.addWidget(self.sentence_result)
        inner_layout.addWidget(sentence_card, 0)
        inner_layout.addStretch(1)

        scroll.setWidget(inner)
        return scroll

    def _build_full_page(self) -> QWidget:
        """
        构建“全文译文”页。

        @return 页面组件
        @author user-lwl
        @date 2026-12-17
        """
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        controls = QFrame()
        controls.setObjectName("Card")
        c_layout = QVBoxLayout(controls)
        c_layout.setContentsMargins(13, 11, 12, 11)
        c_layout.setSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(4)
        self.full_status = QLabel("全文译文")
        self.full_status.setObjectName("CardTitle")
        self.full_status.setWordWrap(True)
        row.addWidget(self.full_status, 1)
        self.full_copy_btn = QPushButton(" 复制译文")
        self.full_copy_btn.setObjectName("GhostButton")
        self.full_copy_btn.setIcon(icons.get_icon("copy", theme.TEXT_SECONDARY, 14))
        self.full_copy_btn.setIconSize(QSize(14, 14))
        self.full_copy_btn.setCursor(Qt.PointingHandCursor)
        self.full_copy_btn.setEnabled(False)
        self.full_copy_btn.clicked.connect(self._copy_full_translation)
        row.addWidget(self.full_copy_btn)
        self.full_action_btn = QPushButton("生成全文译文")
        self.full_action_btn.setObjectName("SecondaryButton")
        self.full_action_btn.setCursor(Qt.PointingHandCursor)
        self.full_action_btn.clicked.connect(self._on_full_action_clicked)
        row.addWidget(self.full_action_btn)
        c_layout.addLayout(row)
        self.full_hint = QLabel("")
        self.full_hint.setObjectName("CardHint")
        self.full_hint.setWordWrap(True)
        c_layout.addWidget(self.full_hint)
        self.full_progress = QProgressBar()
        self.full_progress.setTextVisible(False)
        self.full_progress.hide()
        c_layout.addWidget(self.full_progress)
        layout.addWidget(controls)

        self.full_stack = QStackedWidget()
        self.full_empty = EmptyState(
            "译",
            "全文译文",
            "点击“生成全文译文”，按段落使用本地离线引擎生成中文译文；点击译文段落可在正文中高亮定位对应英文原段。若文章自带参考译文，可直接查看。",
            "EmptyGlyph",
        )
        self.full_empty_btn = QPushButton("生成全文译文")
        self.full_empty_btn.setObjectName("SecondaryButton")
        self.full_empty_btn.setIcon(icons.get_icon("translate", theme.ACCENT_DARK, 15))
        self.full_empty_btn.setIconSize(QSize(15, 15))
        self.full_empty_btn.setCursor(Qt.PointingHandCursor)
        self.full_empty_btn.clicked.connect(self._on_full_action_clicked)
        self.full_empty.button_row.addWidget(self.full_empty_btn, 0, Qt.AlignHCenter)
        self.full_stack.addWidget(self.full_empty)

        self.full_browser = QTextBrowser()
        self.full_browser.setObjectName("FullBrowser")
        self.full_browser.setFrameShape(QFrame.NoFrame)
        self.full_browser.setReadOnly(True)
        self.full_browser.setOpenExternalLinks(False)
        self.full_browser.setAcceptDrops(False)
        self.full_browser.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.full_browser.setContextMenuPolicy(Qt.CustomContextMenu)
        self.full_browser.customContextMenuRequested.connect(self._on_full_browser_context_menu)
        # 监听译文区鼠标点击/双击，定位并高亮正文对应英文段落
        self.full_browser.viewport().installEventFilter(self)
        self.full_stack.addWidget(self.full_browser)
        layout.addWidget(self.full_stack, 1)
        return page

    def _build_vocab_page(self) -> QWidget:
        """
        构建“生词本”页。

        @return 页面组件
        @author user-lwl
        @date 2026-12-17
        """
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        header = QHBoxLayout()
        header.setContentsMargins(2, 0, 2, 0)
        self.vocab_summary = QLabel("我的生词")
        self.vocab_summary.setObjectName("CardTitle")
        header.addWidget(self.vocab_summary)
        header.addStretch(1)
        self.vocab_clear_btn = QPushButton("清空")
        self.vocab_clear_btn.setObjectName("DangerGhostButton")
        self.vocab_clear_btn.setCursor(Qt.PointingHandCursor)
        self.vocab_clear_btn.clicked.connect(self._clear_vocab)
        header.addWidget(self.vocab_clear_btn)
        layout.addLayout(header)
        self.vocab_scroll = QScrollArea()
        self.vocab_scroll.setObjectName("TransparentScroll")
        self.vocab_scroll.setWidgetResizable(True)
        self.vocab_scroll.setFrameShape(QFrame.NoFrame)
        self.vocab_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        self.vocab_list_layout = QVBoxLayout(inner)
        self.vocab_list_layout.setContentsMargins(0, 0, 4, 8)
        self.vocab_list_layout.setSpacing(8)
        self.vocab_scroll.setWidget(inner)
        layout.addWidget(self.vocab_scroll, 1)
        return page

    # ------------------------------------------------------------------
    # 初始化与几何布局
    # ------------------------------------------------------------------
    def _connect_shortcuts(self) -> None:
        """
        绑定全局快捷键。

        @author user-lwl
        @date 2026-12-17
        """
        # 快捷键（保存引用，避免被垃圾回收）
        self._shortcuts: list[QShortcut] = []

        def bind(sequence: str, callback) -> None:
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.activated.connect(callback)
            self._shortcuts.append(shortcut)

        bind("Ctrl+O", self._import_articles)
        bind("Ctrl+F", self._focus_search)
        bind("Ctrl+=", lambda: self._change_font_size(1))
        bind("Ctrl++", lambda: self._change_font_size(1))
        bind("Ctrl+-", lambda: self._change_font_size(-1))
        bind("Ctrl+0", self._reset_font_size)
        bind("Ctrl+T", self._on_translate_all_clicked)
        bind("Ctrl+B", lambda: self._set_left_panel_visible(not self._left_visible))
        bind("Ctrl+J", lambda: self._set_right_panel_visible(not self._right_visible))

    def _focus_search(self) -> None:
        """聚焦左侧搜索框。"""
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def _apply_initial_geometry(self) -> None:
        """
        根据屏幕可用区域计算初始窗口大小并居中显示。

        @author user-lwl
        @date 2026-12-17
        """
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
        else:  # pragma: no cover
            avail = None
        try:
            saved_w = int(self.data.settings.get("window_width", 0) or 0)
        except (TypeError, ValueError):
            saved_w = 0
        try:
            saved_h = int(self.data.settings.get("window_height", 0) or 0)
        except (TypeError, ValueError):
            saved_h = 0
        if avail is not None:
            max_w = max(940, avail.width())
            max_h = max(620, avail.height())
            if saved_w >= 940 and saved_h >= 620 and saved_w <= avail.width() + 10 and saved_h <= avail.height() + 10:
                width, height = saved_w, saved_h
            else:
                width = min(1500, int(avail.width() * 0.92))
                height = min(960, int(avail.height() * 0.90))
            width = max(940, min(width, avail.width()))
            height = max(620, min(height, avail.height()))
            self.resize(width, height)
            self.move(avail.x() + (avail.width() - width) // 2, avail.y() + (avail.height() - height) // 2)
        else:
            self.resize(1380, 880)

    def _apply_splitter_sizes(self) -> None:
        """
        按当前窗口宽度为三栏分配合适的初始宽度。

        @author user-lwl
        @date 2026-12-17
        """
        if not hasattr(self, "splitter"):
            return
        total = max(940, self.width())
        if self._left_visible and self._right_visible:
            left = max(214, min(292, int(total * 0.185)))
            right = max(316, min(412, int(total * 0.265)))
            center = total - left - right - 12
            if center < 400:
                right = max(300, right - (400 - center))
                center = total - left - right - 12
            if center < 360:
                left = max(200, left - (360 - center))
                center = total - left - right - 12
            self.splitter.setSizes([left, max(300, center), right])
        elif self._left_visible:
            left = max(220, min(292, int(total * 0.19)))
            self.splitter.setSizes([left, total - left - 6, 0])
        elif self._right_visible:
            right = max(320, min(420, int(total * 0.28)))
            self.splitter.setSizes([0, total - right - 6, right])
        else:
            self.splitter.setSizes([0, total, 0])

    def _update_center_margins(self) -> None:
        """
        宽屏时限制阅读纸张的最大宽度并水平居中。

        @author user-lwl
        @date 2026-12-17
        """
        width = self.center_pane.width() if hasattr(self, "center_pane") else 900
        extra = max(0, (width - 1040) // 2)
        self.center_layout.setContentsMargins(18 + extra, 12, 18 + extra, 16)
        # 中间栏较窄时隐藏纸张顶部的位置徽标，避免与只读徽标挤压；顶栏面包屑仍显示位置
        if hasattr(self, "location_chip"):
            self.location_chip.setVisible(width >= 600)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt 命名
        """
        监听中间栏尺寸变化与文章标题选区操作。

        @author user-lwl
        @date 2026-12-17
        """
        if hasattr(self, "center_pane") and obj is self.center_pane and event.type() == QEvent.Resize:
            self._update_center_margins()
        elif hasattr(self, "article_title") and obj is self.article_title:
            # 标题同样支持鼠标选中与键盘选区，释放后启动防抖查词/翻译
            if event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
                self._on_title_selection_changed()
            elif event.type() == QEvent.KeyRelease:
                self._on_title_selection_changed()
        elif hasattr(self, "full_browser") and obj is self.full_browser.viewport():
            # 译文区单击、双击或拖选结束时定位对应正文段落
            if event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
                self._on_full_browser_mouse_release(event.pos())
        return super().eventFilter(obj, event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        """窗口缩放时调整 Toast 位置。"""
        super().resizeEvent(event)
        self._reposition_toast()

    def _on_splitter_moved(self, pos: int, index: int) -> None:
        """拖动分隔条后保持 Toast 可见位置正确。"""
        self._reposition_toast()

    # ------------------------------------------------------------------
    # 树形目录
    # ------------------------------------------------------------------
    def _make_group_item(self, text: str, font_size: float, bold: bool, color: str, data: dict[str, Any], path: str) -> QTreeWidgetItem:
        """
        创建不可选中的分组节点。

        @param text 展示文字
        @param font_size 字号（磅）
        @param bold 是否加粗
        @param color 文字颜色
        @param data 节点数据
        @param path 搜索路径
        @return 树节点
        @author user-lwl
        @date 2026-12-17
        """
        item = QTreeWidgetItem([text])
        item.setFlags(Qt.ItemIsEnabled)
        item.setFont(0, theme.ui_font(font_size, bold))
        item.setForeground(0, QBrush(QColor(color)))
        item.setData(0, ROLE_DATA, data)
        item.setData(0, ROLE_PATH, path)
        return item

    def _refresh_tree(self) -> None:
        """
        重建文章目录树（内置文章 + 我的文章），并保持当前文章选中状态。

        @author user-lwl
        @date 2026-12-17
        """
        self._tree_guard = True
        self.tree.blockSignals(True)
        self._tree_guard = False
        self.tree.clear()
        self._tree_items_by_article = {}
        self._year_items = []
        self._builtin_root = None
        self._my_root = None

        library = self.data.library
        builtin = library.builtin_articles
        # ---------- 内置文章 ----------
        root = QTreeWidgetItem([f"内置文章 · {len(builtin)} 篇"])
        root.setFlags(Qt.ItemIsEnabled)
        root.setFont(0, theme.ui_font(10, True))
        root.setForeground(0, QBrush(QColor(theme.TEXT)))
        root.setIcon(0, icons.get_icon("book", theme.ACCENT, 16))
        root.setData(0, ROLE_DATA, {"type": "group"})
        root.setData(0, ROLE_PATH, "内置文章 内置真题 研考 考研英语 历年真题")
        self.tree.addTopLevelItem(root)
        self._builtin_root = root

        # 本地未提供可选的文章库数据时给出明确提示，不影响导入与阅读自己的文章
        if not builtin:
            placeholder = QTreeWidgetItem(["暂无内置文章，可直接导入自己的文章"])
            placeholder.setFlags(Qt.NoItemFlags)
            placeholder.setFont(0, theme.ui_font(9, False))
            placeholder.setForeground(0, QBrush(QColor(theme.TEXT_MUTED)))
            placeholder.setData(0, ROLE_DATA, {"type": "placeholder"})
            placeholder.setData(0, ROLE_PATH, "")
            root.addChild(placeholder)

        grouped: dict[int, dict[str, dict[str, list[Article]]]] = {}
        for article in builtin:
            if not article.year:
                continue
            grouped.setdefault(int(article.year), {}).setdefault(article.exam_key, {}).setdefault(article.section_key, []).append(article)

        for year in sorted(grouped.keys(), reverse=True):
            year_label = f"{year}年研考"
            year_item = QTreeWidgetItem([year_label])
            year_item.setFlags(Qt.ItemIsEnabled)
            year_item.setFont(0, theme.ui_font(10, True))
            year_item.setForeground(0, QBrush(QColor(theme.TEXT)))
            year_item.setData(0, ROLE_DATA, {"type": "year", "year": year})
            year_item.setData(0, ROLE_PATH, f"内置文章 内置真题 {year_label} {year} {year}年 研考 历年真题")
            root.addChild(year_item)
            self._year_items.append(year_item)
            year_count = sum(len(v) for exam in grouped[year].values() for v in exam.values())
            year_item.setToolTip(0, f"{year_label}，共 {year_count} 篇")

            for exam_key in EXAM_ORDER:
                if exam_key not in grouped[year]:
                    continue
                exam_articles = grouped[year][exam_key]
                exam_name = next(iter(a.exam for a in (x for sec in exam_articles.values() for x in sec)))
                alias = {"en1": "英语一", "en2": "英语二", "old": "英语一二通用 2010年前"}.get(exam_key, exam_name)
                exam_item = QTreeWidgetItem([exam_name])
                exam_item.setFlags(Qt.ItemIsEnabled)
                exam_item.setFont(0, theme.ui_font(9.5, True))
                exam_item.setForeground(0, QBrush(QColor(theme.ACCENT_DARK if exam_key != "old" else theme.TEXT_SECONDARY)))
                exam_item.setData(0, ROLE_DATA, {"type": "exam", "exam_key": exam_key})
                exam_item.setData(0, ROLE_PATH, f"内置文章 内置真题 {year_label} {year} {exam_name} {alias}")
                if exam_key == "old":
                    exam_item.setToolTip(0, "2010 年起考研英语分为英语（一）与英语（二）；2000-2009 年为改革前的考研英语，不分英语（一）/（二），统一显示为“英语”。")
                year_item.addChild(exam_item)

                for section_key in SECTION_ORDER:
                    if section_key not in exam_articles:
                        continue
                    section_articles = exam_articles[section_key]
                    section_name = section_articles[0].section
                    section_item = QTreeWidgetItem([section_name])
                    section_item.setFlags(Qt.ItemIsEnabled)
                    section_item.setFont(0, theme.ui_font(9.5, False))
                    section_item.setForeground(0, QBrush(QColor(theme.TEXT_SECONDARY)))
                    section_item.setData(0, ROLE_DATA, {"type": "section"})
                    section_item.setData(0, ROLE_PATH, f"内置文章 内置真题 {year_label} {year} {exam_name} {alias} {section_name} 阅读 新题型")
                    exam_item.addChild(section_item)

                    def label_order(art: Article) -> int:
                        match = re.search(r"(\d+)", art.label or "")
                        return int(match.group(1)) if match else 9

                    for article in sorted(section_articles, key=label_order):
                        if article.title_is_custom and article.title:
                            leaf_text = f"{article.label} · {short_text(article.title, 26)}"
                        else:
                            leaf_text = article.label or article.section
                        leaf = QTreeWidgetItem([leaf_text])
                        leaf.setFont(0, theme.ui_font(9.5, False))
                        leaf.setForeground(0, QBrush(QColor(theme.TEXT)))
                        leaf.setIcon(0, icons.get_icon("doc", theme.TEXT_MUTED, 14))
                        leaf.setData(0, ROLE_DATA, {"type": "article", "id": article.id})
                        title_part = article.title if article.title_is_custom else ""
                        leaf.setData(
                            0,
                            ROLE_PATH,
                            f"内置文章 内置真题 {year_label} {year} {exam_name} {alias} {article.section} {article.label} {title_part}",
                        )
                        leaf.setToolTip(
                            0,
                            f"{article.display_title()}\n{article.location_text}\n{article.word_count} 词 · 内置文章（只读）",
                        )
                        section_item.addChild(leaf)
                        self._tree_items_by_article[article.id] = leaf

        # ---------- 我的文章 ----------
        user_articles = library.user_articles
        my_root = QTreeWidgetItem([f"我的文章 · {len(user_articles)} 篇"])
        my_root.setFlags(Qt.ItemIsEnabled)
        my_root.setFont(0, theme.ui_font(10, True))
        my_root.setForeground(0, QBrush(QColor(theme.TEXT)))
        my_root.setIcon(0, icons.get_icon("folder", theme.ACCENT, 16))
        my_root.setData(0, ROLE_DATA, {"type": "my_root"})
        my_root.setData(0, ROLE_PATH, "我的文章 导入")
        self.tree.addTopLevelItem(my_root)
        self._my_root = my_root
        if not user_articles:
            placeholder = QTreeWidgetItem(["还没有导入文章"])
            placeholder.setFlags(Qt.NoItemFlags)
            placeholder.setFont(0, theme.ui_font(9, False))
            placeholder.setForeground(0, QBrush(QColor(theme.TEXT_MUTED)))
            placeholder.setData(0, ROLE_DATA, {"type": "placeholder"})
            placeholder.setData(0, ROLE_PATH, "")
            my_root.addChild(placeholder)
        else:
            for article in user_articles:
                leaf = QTreeWidgetItem([short_text(article.title, 28)])
                leaf.setFont(0, theme.ui_font(9.5, False))
                leaf.setForeground(0, QBrush(QColor(theme.TEXT)))
                leaf.setIcon(0, icons.get_icon("doc", theme.ACCENT, 14))
                leaf.setData(0, ROLE_DATA, {"type": "article", "id": article.id})
                leaf.setData(
                    0,
                    ROLE_PATH,
                    f"我的文章 导入 {article.title} {article.format} {article.original_filename}",
                )
                leaf.setToolTip(
                    0,
                    f"{article.title}\n{article.word_count} 词 · {article.format.upper() or 'TXT'} · 更新于 {article.updated_at or '—'}",
                )
                my_root.addChild(leaf)
                self._tree_items_by_article[article.id] = leaf

        self.tree.blockSignals(False)
        self._tree_guard = False

        # 保持当前文章选中
        if self.current_article and self.current_article.id in self._tree_items_by_article:
            item = self._tree_items_by_article[self.current_article.id]
            self.tree.blockSignals(True)
            self.tree.setCurrentItem(item)
            self.tree.blockSignals(False)
            self._expand_to_item(item)
        self._filter_tree(self.search_edit.text())

    def _expand_to_item(self, item: QTreeWidgetItem) -> None:
        """
        展开指定树节点的全部祖先节点。

        @param item 树节点
        @author user-lwl
        @date 2026-12-17
        """
        parent = item.parent()
        chain: list[QTreeWidgetItem] = []
        while parent is not None:
            chain.append(parent)
            parent = parent.parent()
        for node in reversed(chain):
            node.setExpanded(True)

    def _restore_tree_expansion(self) -> None:
        """
        恢复目录树的默认展开状态：未选文章时年份节点保持折叠；已选文章时展开当前文章路径；我的文章展开。

        @author user-lwl
        @date 2026-12-17
        """
        if self._builtin_root is not None:
            self._builtin_root.setExpanded(True)
        for year_item in self._year_items:
            year_item.setExpanded(False)
            for i in range(year_item.childCount()):
                exam_item = year_item.child(i)
                exam_item.setExpanded(False)
                for j in range(exam_item.childCount()):
                    exam_item.child(j).setExpanded(False)
        if self.current_article and self.current_article.is_builtin and self.current_article.id in self._tree_items_by_article:
            self._expand_to_item(self._tree_items_by_article[self.current_article.id])
        if self._my_root is not None:
            self._my_root.setExpanded(True)

    def _filter_tree(self, text: str = "") -> None:
        """
        根据搜索词过滤文章目录，并自动展开匹配分支。

        @param text 搜索词
        @author user-lwl
        @date 2026-12-17
        """
        query = (text or "").strip().lower()
        tokens = [t for t in query.split() if t]

        def visit(item: QTreeWidgetItem) -> bool:
            data = item.data(0, ROLE_DATA) or {}
            path = str(item.data(0, ROLE_PATH) or "").lower()
            child_match = False
            for idx in range(item.childCount()):
                if visit(item.child(idx)):
                    child_match = True
            if data.get("type") == "placeholder":
                visible = not tokens
            elif not tokens:
                visible = True
            else:
                own_match = all(token in path for token in tokens) if path else False
                visible = own_match or child_match
            item.setHidden(not visible)
            if tokens and visible and item.childCount() > 0:
                item.setExpanded(True)
            return visible

        for idx in range(self.tree.topLevelItemCount()):
            visit(self.tree.topLevelItem(idx))
        if not tokens:
            self._tree_guard = True
            self._restore_tree_expansion()
            self._tree_guard = False

    def _on_tree_current_changed(self, current: QTreeWidgetItem | None, previous: QTreeWidgetItem | None) -> None:
        """
        目录树当前项变化时加载对应文章。

        @param current 当前节点
        @param previous 之前的节点
        @author user-lwl
        @date 2026-12-17
        """
        if self._tree_guard or current is None:
            return
        data = current.data(0, ROLE_DATA) or {}
        if data.get("type") == "article":
            article_id = str(data.get("id") or "")
            if article_id and (not self.current_article or self.current_article.id != article_id):
                self._load_article(article_id)

    def _select_tree_article(self, article_id: str) -> None:
        """
        在目录树中选中并加载指定文章。

        @param article_id 文章 ID
        @author user-lwl
        @date 2026-12-17
        """
        item = self._tree_items_by_article.get(article_id)
        if item is None:
            return
        self._expand_to_item(item)
        self.tree.blockSignals(True)
        self.tree.setCurrentItem(item)
        self.tree.blockSignals(False)
        self.tree.scrollToItem(item)
        if not self.current_article or self.current_article.id != article_id:
            self._load_article(article_id)

    def _on_tree_context_menu(self, pos: QPoint) -> None:
        """
        目录树右键菜单：我的文章可编辑/删除，内置文章只读仅可复制全文。

        @param pos 鼠标位置
        @author user-lwl
        @date 2026-12-17
        """
        item = self.tree.itemAt(pos)
        if item is None:
            return
        data = item.data(0, ROLE_DATA) or {}
        if data.get("type") != "article":
            return
        article = self.data.library.get(str(data.get("id") or ""))
        if article is None:
            return
        menu = QMenu(self)
        if article.is_user:
            edit_action = menu.addAction(icons.get_icon("edit", theme.TEXT_SECONDARY, 15), "编辑文章")
            delete_action = menu.addAction(icons.get_icon("trash", theme.DANGER, 15), "删除文章")
            menu.addSeparator()
            copy_action = menu.addAction(icons.get_icon("copy", theme.TEXT_SECONDARY, 15), "复制全文")
            chosen = menu.exec_(self.tree.viewport().mapToGlobal(pos))
            if chosen == edit_action:
                self._edit_article_by_id(article.id)
            elif chosen == delete_action:
                self._delete_user_article(article.id)
            elif chosen == copy_action:
                self._copy_text(article.body_text, "已复制全文")
        else:
            copy_action = menu.addAction(icons.get_icon("copy", theme.TEXT_SECONDARY, 15), "复制全文")
            note_action = menu.addAction(icons.get_icon("lock", theme.TEXT_MUTED, 15), "内置文章只读，不可修改")
            note_action.setEnabled(False)
            chosen = menu.exec_(self.tree.viewport().mapToGlobal(pos))
            if chosen == copy_action:
                self._copy_text(article.body_text, "已复制全文")

    # ------------------------------------------------------------------
    # 文章加载与渲染
    # ------------------------------------------------------------------
    def _initial_select(self) -> None:
        """
        启动时不自动打开任何文章，展示空状态引导，由用户自行从左侧目录选择。

        @author user-lwl
        @date 2026-12-17
        """
        self._show_empty_article_state()

    def _show_empty_article_state(self) -> None:
        """
        显示未选择文章时的空状态：隐藏文章头部与正文，展示阅读引导并清空相关面板。

        @author user-lwl
        @date 2026-12-17
        """
        self.current_article = None
        self.ref_index = None
        self.article_token += 1
        if self.full_cancel_event is not None:
            self.full_cancel_event.set()
        self.full_generation += 1
        self.dict_generation += 1
        self.trans_generation += 1
        self.full_cancel_event = None
        self.full_loading = False
        self.full_error = ""
        self.full_article_id = ""
        self.full_paragraphs = []
        self.full_sources = []
        self.full_done_count = 0
        self.full_total_pending = 0
        self.full_title_generation += 1
        if self.full_title_cancel_event is not None:
            self.full_title_cancel_event.set()
        self.full_title_cancel_event = None
        self.full_title_zh = None
        self.full_title_source = ""
        self.full_title_loading = False
        self.full_title_error = ""
        self._linked_para_index = -1
        self._clear_link_highlights()
        self._reset_lookup_cards()

        self.breadcrumb.setText("")
        self.article_header_bar.hide()
        self.article_title.setText("")
        self.article_title.hide()
        self.article_meta.setText("")
        self.article_meta.hide()
        self.article_divider.hide()
        self.browser.clear()
        self.browser.hide()
        self.article_empty.show()

        # 右侧全文译文页同步回到未选择文章的提示状态
        self.full_browser.clear()
        self.full_status.setText("全文译文")
        self.full_copy_btn.setEnabled(False)
        self.full_action_btn.hide()
        self.full_progress.hide()
        self.full_hint.setText("从左侧选择一篇文章后，可在此查看参考译文或生成中文全文译文。")
        self.full_empty.set_content(
            "译",
            "全文译文",
            "从左侧选择一篇文章后，可在此查看内置参考译文或生成整篇中文译文。",
        )
        self.full_empty_btn.hide()
        self.full_stack.setCurrentWidget(self.full_empty)

        self.setWindowTitle("ReadTrans 英语精读")
        self.tree.blockSignals(True)
        self.tree.setCurrentItem(None)
        self.tree.clearSelection()
        self.tree.blockSignals(False)

    def _load_article(self, article_id: str, switch_to_tab: bool = True) -> None:
        """
        加载并渲染文章，重置划词与全文翻译状态。

        @param article_id 文章 ID
        @param switch_to_tab 是否将右侧面板切回“划词精读”
        @author user-lwl
        @date 2026-12-17
        """
        article = self.data.library.get(article_id)
        if article is None:
            self.show_toast("文章不存在或已被删除", error=True)
            return
        self.article_token += 1
        self._loading_article = True
        try:
            # 作废旧文章的后台任务
            if self.full_cancel_event is not None:
                self.full_cancel_event.set()
            self.full_generation += 1
            self.dict_generation += 1
            self.trans_generation += 1
            self.full_cancel_event = None
            self.full_loading = False

            self.current_article = article
            self.ref_index = ReferenceIndex(article) if article.is_builtin else None
            self._selection_source = "browser"
            self.sel_timer.stop()
            self._linked_para_index = -1
            self._clear_link_highlights()
            self._reset_lookup_cards()
            # 从空状态切换到文章阅读视图
            self.article_empty.hide()
            self.article_header_bar.show()
            self.article_title.show()
            self.article_meta.show()
            self.article_divider.show()
            self.browser.show()
            self._update_article_header()
            self.location_chip.setVisible(self.center_pane.width() >= 600)
            self._render_article(preserve_scroll=False)
            self._init_full_state(article)
            self.breadcrumb.setText(article.location_text)
            self.setWindowTitle(f"{short_text(article.display_title(), 36)} · ReadTrans")
            item = self._tree_items_by_article.get(article.id)
            if item is not None:
                self._expand_to_item(item)
                self.tree.blockSignals(True)
                self.tree.setCurrentItem(item)
                self.tree.blockSignals(False)
        finally:
            self._loading_article = False
        if switch_to_tab:
            self._set_right_tab(TAB_STUDY)

    def _update_article_header(self) -> None:
        """
        更新中间栏文章头部信息（位置、只读/可编辑标记、标题与元信息）。

        @author user-lwl
        @date 2026-12-17
        """
        article = self.current_article
        if article is None:
            return
        self.location_chip.setText(article.location_text)
        if article.is_builtin:
            self.badge_label.setText("内置文章 · 只读")
            self.badge_label.setObjectName("BuiltinBadge")
            self._repolish(self.badge_label)
            self.badge_label.setVisible(True)
            self.edit_btn.setVisible(False)
            self.delete_btn.setVisible(False)
            meta = f"{article.word_count} 词 · {len(article.paragraphs)} 段 · "
            meta += "含参考译文，可离线查看" if article.has_reference_translation else "可用离线引擎生成全文译文"
            self.article_meta.setText(meta)
        else:
            self.badge_label.setVisible(False)
            self.edit_btn.setVisible(True)
            self.delete_btn.setVisible(True)
            fmt = article.format.upper() if article.format else "TXT"
            meta = f"{article.word_count} 词 · {len(article.paragraphs)} 段 · {fmt} 导入"
            if article.original_filename:
                meta += f" · 原文件：{short_text(article.original_filename, 34)}"
            if article.updated_at:
                meta += f" · 更新于 {article.updated_at[:16]}"
            self.article_meta.setText(meta)
        self.article_title.setText(article.display_title())
        self.article_title.setSelection(0, 0)
        title_pt = max(16.5, min(25.0, self.font_px * 0.86))
        self.article_title.setFont(theme.article_font(title_pt, bold=True))
        self.article_title.setStyleSheet(f"color:{theme.TEXT};")
        self._repolish(self.article_title)

    def _render_article(self, preserve_scroll: bool = True) -> None:
        """
        渲染文章正文并设置行距、段距。

        @param preserve_scroll 是否保持当前滚动位置
        @author user-lwl
        @date 2026-12-17
        """
        article = self.current_article
        if article is None:
            return
        bar = self.browser.verticalScrollBar()
        old_value = bar.value() if preserve_scroll else 0
        was_loading = self._loading_article
        self._loading_article = True
        try:
            self.browser.setHtml(render_article_html(article, self.font_px))
            apply_article_typography(self.browser.document(), self.font_px)
            cursor = QTextCursor(self.browser.document())
            cursor.movePosition(QTextCursor.Start)
            self.browser.setTextCursor(cursor)
            bar.setValue(0 if not preserve_scroll else min(old_value, bar.maximum()))
        finally:
            self._loading_article = was_loading

    def _reset_lookup_cards(self) -> None:
        """
        重置词典卡片与句段翻译卡片为初始空状态。

        @author user-lwl
        @date 2026-12-17
        """
        self.dict_generation += 1
        self.trans_generation += 1
        self.current_dict_result = None
        self._dict_word_key = ""
        self._dict_context = ""
        self._last_translation_text = ""
        self._last_translation_zh = ""
        self._last_translation_provider = ""
        self._last_translation_cached = False
        self.dict_content.hide()
        self.dict_source_badge.hide()
        self.dict_empty.set_content("Aa", "划词即查", DICT_EMPTY_HINT)
        self.dict_empty.show()
        self.sentence_empty.set_content("译", "选中即译", SENTENCE_EMPTY_HINT)
        self.sentence_empty.show()
        self.sentence_result.hide()
        self.sentence_loading.hide()
        self.sentence_error.hide()
        self.retry_row_widget.hide()
        self.sentence_badge.hide()
        self.sentence_trans.show()
        self.copy_translation_btn.setEnabled(False)
        self.word_input.blockSignals(True)
        self.word_input.clear()
        self.word_input.blockSignals(False)

    def _change_font_size(self, delta: int) -> None:
        """
        按步长调整文章字号并持久化。

        @param delta 字号变化量（逻辑像素）
        @author user-lwl
        @date 2026-12-17
        """
        self._apply_font_size(self.font_px + delta, persist=True)

    def _reset_font_size(self) -> None:
        """恢复默认字号。"""
        self._apply_font_size(DEFAULT_FONT_PX, persist=True)

    def _apply_font_size(self, size: int, persist: bool = True) -> None:
        """
        应用文章字号到标题、正文与全文译文。

        @param size 目标字号（逻辑像素）
        @param persist 是否写入设置
        @author user-lwl
        @date 2026-12-17
        """
        new_size = max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, int(size)))
        if persist:
            try:
                self.data.settings.set("article_font_size", new_size)
            except Exception:
                pass
        if new_size == self.font_px:
            self.font_label.setText(str(self.font_px))
            return
        self.font_px = new_size
        self.font_label.setText(str(self.font_px))
        if self.current_article is not None:
            self._update_article_header()
            self._render_article(preserve_scroll=True)
            if self.full_article_id == self.current_article.id:
                self._render_full_translation(preserve_scroll=True)
                if self._linked_para_index >= 0:
                    self._highlight_linked_paragraph(self._linked_para_index, scroll=False)

    # ------------------------------------------------------------------
    # 面板切换 / 搜索 / Toast
    # ------------------------------------------------------------------
    def _apply_panel_visibility(self, initial: bool = False) -> None:
        """
        应用左右面板的显示状态。

        @param initial 是否为启动初始化
        @author user-lwl
        @date 2026-12-17
        """
        self.sidebar.setVisible(self._left_visible)
        self.right_panel.setVisible(self._right_visible)
        self.sidebar_toggle.setChecked(self._left_visible)
        self.panel_toggle.setChecked(self._right_visible)
        if not initial:
            self._apply_splitter_sizes()

    def _set_left_panel_visible(self, visible: bool) -> None:
        """
        显示或隐藏左侧目录栏。

        @param visible 是否显示
        @author user-lwl
        @date 2026-12-17
        """
        visible = bool(visible)
        if visible == self._left_visible:
            return
        self._left_visible = visible
        self._apply_panel_visibility()
        try:
            self.data.settings.set("left_panel_visible", visible)
        except Exception:
            pass

    def _set_right_panel_visible(self, visible: bool) -> None:
        """
        显示或隐藏右侧精读面板。

        @param visible 是否显示
        @author user-lwl
        @date 2026-12-17
        """
        visible = bool(visible)
        if visible == self._right_visible:
            return
        self._right_visible = visible
        self._apply_panel_visibility()
        try:
            self.data.settings.set("right_panel_visible", visible)
        except Exception:
            pass

    def _set_right_tab(self, index: int) -> None:
        """
        切换右侧面板页签；若面板隐藏则自动显示。

        @param index 页签索引（0 划词精读 / 1 全文译文 / 2 生词本）
        @author user-lwl
        @date 2026-12-17
        """
        index = max(0, min(2, int(index)))
        self._current_tab = index
        if not self._right_visible:
            self._set_right_panel_visible(True)
        for i, button in enumerate(self.tab_buttons):
            button.setChecked(i == index)
        self.right_stack.setCurrentIndex(index)
        if index == TAB_VOCAB:
            self._refresh_vocab_page()
        elif index == TAB_FULL and not self._loading_article:
            # 切到全文译文时确保标题也进入翻译流程
            self._ensure_full_title_translation()

    def _reposition_toast(self) -> None:
        """将 Toast 定位到窗口底部居中。"""
        if not hasattr(self, "toast") or not self.toast.isVisible():
            return
        self.toast.adjustSize()
        x = max(10, (self.width() - self.toast.width()) // 2)
        y = max(10, self.height() - self.toast.height() - 28)
        self.toast.move(x, y)

    def show_toast(self, message: str, error: bool = False) -> None:
        """
        显示底部浮动提示。

        @param message 提示文字
        @param error 是否为错误样式
        @author user-lwl
        @date 2026-12-17
        """
        self.toast.setObjectName("ToastError" if error else "Toast")
        self._repolish(self.toast)
        self.toast.setText(message)
        self.toast.adjustSize()
        self._reposition_toast()
        self.toast.show()
        self.toast.raise_()
        self.toast_timer.start(2600)

    @staticmethod
    def _repolish(widget: QWidget) -> None:
        """在动态修改 objectName 后刷新控件样式。"""
        style = widget.style()
        if style is not None:
            style.unpolish(widget)
            style.polish(widget)
        widget.update()

    def _copy_text(self, text: str, toast: str = "已复制到剪贴板") -> None:
        """
        复制文本到系统剪贴板并提示。

        @param text 待复制文本
        @param toast 提示文字
        @author user-lwl
        @date 2026-12-17
        """
        if not text:
            self.show_toast("没有可复制的内容", error=True)
            return
        QApplication.clipboard().setText(text)
        self.show_toast(toast)

    @staticmethod
    def _clear_layout(layout) -> None:
        """
        清空布局中的所有子项。

        @param layout 布局对象
        @author user-lwl
        @date 2026-12-17
        """
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
                continue
            child = item.layout()
            if child is not None:
                MainWindow._clear_layout(child)

    # ------------------------------------------------------------------
    # 划词：选区处理、查词、句段翻译
    # ------------------------------------------------------------------
    def _on_selection_changed(self) -> None:
        """正文选区变化后启动防抖计时，避免拖动过程中频繁触发查询。"""
        if self._loading_article or self.current_article is None:
            return
        self._selection_source = "browser"
        self.sel_timer.start(180)

    def _on_title_selection_changed(self) -> None:
        """
        文章标题选区变化后启动防抖计时，使标题中的单词或句子也能查词/翻译。

        @author user-lwl
        @date 2026-12-17
        """
        if self._loading_article or self.current_article is None:
            return
        if not self.article_title.hasSelectedText():
            return
        self._selection_source = "title"
        self.sel_timer.start(180)

    def _process_selection(self) -> None:
        """
        处理当前选区：标题或正文中的单词查词典，句子/短语翻译。

        @author user-lwl
        @date 2026-12-17
        """
        if self._loading_article or self.current_article is None:
            return
        raw = ""
        if self._selection_source == "title":
            if self.article_title.hasSelectedText():
                raw = self.article_title.selectedText()
            else:
                self._selection_source = "browser"
        if not raw:
            cursor = self.browser.textCursor()
            if cursor.hasSelection():
                raw = cursor.selectedText()
            elif self.article_title.hasSelectedText():
                raw = self.article_title.selectedText()
        if not raw:
            return
        kind, text = classify_selection(raw)
        if kind == "empty":
            return
        if not self.auto_lookup:
            return
        self._handle_selection(kind, text)

    def _handle_selection(self, kind: str, text: str) -> None:
        """
        根据选区类型执行查词或翻译。

        @param kind 选区类型（word/phrase/sentence）
        @param text 清理后的选区文本
        @author user-lwl
        @date 2026-12-17
        """
        if kind == "word":
            self._lookup_word(text)
        else:
            self._translate_selection(text)

    def _on_manual_lookup(self) -> None:
        """
        处理右侧输入框的手动查询/翻译。

        @author user-lwl
        @date 2026-12-17
        """
        raw = self.word_input.text().strip()
        if not raw:
            self.show_toast("请输入英文单词或句子", error=True)
            return
        kind, text = classify_selection(raw)
        if kind == "empty":
            self.show_toast("请输入英文单词或句子", error=True)
            return
        self._handle_selection(kind, text)

    def _show_dict_status(self, glyph: str, title: str, hint: str) -> None:
        """
        在词典卡片中显示空/加载/未找到状态。

        @param glyph 标记文字
        @param title 标题
        @param hint 说明文字
        @author user-lwl
        @date 2026-12-17
        """
        self.current_dict_result = None
        self._dict_word_key = ""
        self.dict_content.hide()
        self.dict_source_badge.hide()
        self.dict_empty.set_content(glyph, title, hint)
        self.dict_empty.show()

    def _lookup_word(self, word: str) -> None:
        """
        查询单词：使用随程序打包的离线词典，未收录时给出提示。

        @param word 查询词
        @author user-lwl
        @date 2026-12-17
        """
        display = normalize_apostrophes(word or "").strip().strip("\"'“”‘’()[]{}<>.,;:!?，。；：！？")
        if not display:
            return
        self._set_right_tab(TAB_STUDY)
        self.dict_generation += 1
        local = self.dictionary.lookup_local(display)
        if local is not None:
            self._show_dictionary(local, requested=display)
            return
        self._show_dict_status(
            "?",
            f"未收录 “{display}”",
            "离线词典未收录该词。可以选中包含它的短语或句子进行离线翻译，或检查拼写是否正确。",
        )

    def _find_context_sentence(self, word: str) -> str:
        """
        在当前文章中查找包含指定单词的第一个句子，用作生词本上下文。

        @param word 单词
        @return 上下文句子（最长约 260 字符），未找到返回空字符串
        @author user-lwl
        @date 2026-12-17
        """
        article = self.current_article
        if article is None:
            return ""
        target = normalize_apostrophes(word).lower()
        pattern = re.compile(r"(?<![A-Za-z])" + re.escape(target) + r"(?![A-Za-z])", flags=re.I)
        for para in article.paragraphs:
            for sent in re.split(r"(?<=[.!?])\s+", para.en):
                if pattern.search(normalize_apostrophes(sent)):
                    return sent.strip()[:260]
        return ""

    def _show_dictionary(self, result: DictionaryResult, requested: str = "") -> None:
        """
        展示词典查询结果并更新“加入生词本”按钮状态。

        @param result 查询结果
        @param requested 用户查询词
        @author user-lwl
        @date 2026-12-17
        """
        self.current_dict_result = result
        self._dict_word_key = result.word or requested
        self._dict_context = self._find_context_sentence(result.word or requested)
        self.dict_empty.hide()
        self.dict_content.show()
        self.dict_word.setText(result.word)
        self.dict_phonetic.setText(result.phonetic_display or "暂无音标")
        if result.base_word and result.base_word.lower() != result.word.lower():
            self.dict_base_label.setText(f"原形：{result.base_word}")
            self.dict_base_label.show()
        else:
            self.dict_base_label.hide()
        self.dict_source_badge.setText("离线词典")
        self.dict_source_badge.setObjectName("SourceBadge")
        self._repolish(self.dict_source_badge)
        self.dict_source_badge.show()
        # 标签
        self._clear_layout(self.dict_tags_layout)
        tags: list[str] = list(result.tag_labels())
        for tag in tags:
            chip = QLabel(tag)
            chip.setObjectName("TagChipAccent" if tag in ("考研", "四级", "六级") else "TagChip")
            self.dict_tags_layout.addWidget(chip)
        self.dict_tags_widget.setVisible(bool(tags))
        self.dict_meaning.setText(render_dictionary_html(result))
        self._update_dict_word_ui()

    def _update_dict_word_ui(self) -> None:
        """根据生词本状态更新词典卡片的加入/移出按钮。"""
        result = self.current_dict_result
        if result is None:
            self.add_vocab_btn.setText(" 加入生词本")
            self.add_vocab_btn.setIcon(icons.get_icon("plus", theme.ACCENT_DARK, 15))
            return
        word = result.word or self._dict_word_key
        if self.data.vocab.contains(word):
            self.add_vocab_btn.setText(" 已加入生词本")
            self.add_vocab_btn.setIcon(icons.get_icon("check", theme.ACCENT_DARK, 15))
            self.add_vocab_btn.setToolTip("点击将该词移出生词本")
        else:
            self.add_vocab_btn.setText(" 加入生词本")
            self.add_vocab_btn.setIcon(icons.get_icon("plus", theme.ACCENT_DARK, 15))
            self.add_vocab_btn.setToolTip("将当前单词加入生词本，便于集中复习")

    def _toggle_vocab(self) -> None:
        """
        将当前查询到的单词加入或移出生词本。

        @author user-lwl
        @date 2026-12-17
        """
        result = self.current_dict_result
        if result is None:
            return
        word = result.word or self._dict_word_key
        if self.data.vocab.contains(word):
            self.data.vocab.remove(word)
            self.show_toast(f"已移出生词本：{word}")
        else:
            article = self.current_article
            self.data.vocab.add(
                word=word,
                phonetic=result.phonetic_display,
                translation=result.translation,
                article_id=article.id if article else "",
                article_title=article.display_title() if article else "",
                context=self._dict_context,
            )
            self.show_toast(f"已加入生词本：{word}")
        self._update_dict_word_ui()
        self._update_vocab_badge()
        self._refresh_vocab_page()

    def _set_sentence_badge(self, text: str, warm: bool = False) -> None:
        """
        设置句段翻译来源徽标。

        @param text 徽标文字
        @param warm 是否使用琥珀色样式（默认使用墨绿样式）
        @author user-lwl
        @date 2026-12-17
        """
        self.sentence_badge.setText(text)
        self.sentence_badge.setObjectName("SourceBadgeOnline" if warm else "SourceBadge")
        self._repolish(self.sentence_badge)
        self.sentence_badge.show()

    def _translate_selection(self, text: str) -> None:
        """
        翻译选区文本：内置文章优先匹配参考译文，否则调用本地离线翻译引擎。

        @param text 选区原文
        @author user-lwl
        @date 2026-12-17
        """
        source = " ".join(normalize_apostrophes(text).split()).strip()
        if not source:
            return
        self._set_right_tab(TAB_STUDY)
        self._last_translation_text = source
        self._last_translation_zh = ""
        self._last_translation_provider = ""
        self._last_translation_cached = False
        # 内置参考译文优先，离线即时显示
        if self.ref_index is not None:
            zh, match_kind = self.ref_index.lookup(text)
            if zh:
                badge = "参考译文" if match_kind == "sentence" else "参考段落译文"
                self._show_translation_result(source, zh, badge, warm=False, cached=False)
                return
        self.trans_generation += 1
        gen = self.trans_generation
        self._show_translation_loading(source)
        worker = TranslateWorker(self.translator, text)
        worker.signals.done.connect(lambda zh, provider, cached, error, g=gen: self._on_translate_done(g, zh, provider, cached, error))
        self._start_worker(worker)

    def _show_translation_loading(self, source: str) -> None:
        """
        显示句段翻译加载状态。

        @param source 原文
        @author user-lwl
        @date 2026-12-17
        """
        self.sentence_empty.hide()
        self.sentence_result.hide()
        self.sentence_badge.hide()
        self.copy_translation_btn.setEnabled(False)
        self.sentence_loading_source.setText(source)
        self.sentence_loading.show()

    def _show_translation_result(self, source: str, zh: str, badge: str, warm: bool, cached: bool) -> None:
        """
        显示句段翻译结果。

        @param source 原文
        @param zh 译文
        @param badge 来源徽标文字
        @param warm 徽标是否使用琥珀色样式
        @param cached 是否来自缓存
        @author user-lwl
        @date 2026-12-17
        """
        self.sentence_loading.hide()
        self.sentence_empty.hide()
        self.sentence_result.show()
        self.sentence_source.setText(source)
        self.sentence_trans.setText(zh)
        self.sentence_trans.show()
        self.sentence_error.hide()
        self.retry_row_widget.hide()
        self._last_translation_zh = zh
        self._set_sentence_badge(badge, warm)
        self.copy_translation_btn.setEnabled(bool(zh))

    def _show_translation_error(self, source: str, message: str) -> None:
        """
        显示句段翻译失败状态与重试入口。

        @param source 原文
        @param message 错误信息
        @author user-lwl
        @date 2026-12-17
        """
        self.sentence_loading.hide()
        self.sentence_empty.hide()
        self.sentence_result.show()
        self.sentence_source.setText(source)
        self.sentence_trans.hide()
        self.sentence_badge.hide()
        self.sentence_error.setText(message or TRANSLATION_UNAVAILABLE_MESSAGE)
        self.sentence_error.show()
        self.retry_row_widget.show()
        self.copy_translation_btn.setEnabled(False)

    def _on_translate_done(self, generation: int, zh: str, provider: str, cached: bool, error: str) -> None:
        """
        离线翻译完成回调。

        @param generation 翻译代次
        @param zh 译文
        @param provider 通道名称
        @param cached 是否命中缓存
        @param error 错误信息
        @author user-lwl
        @date 2026-12-17
        """
        if generation != self.trans_generation:
            return
        if error or not zh:
            self._last_translation_zh = ""
            self._show_translation_error(self._last_translation_text, error or TRANSLATION_UNAVAILABLE_MESSAGE)
            return
        self._last_translation_provider = provider
        self._last_translation_cached = cached
        badge = f"{provider}" + (" · 缓存" if cached else "")
        self._show_translation_result(self._last_translation_text, zh, badge, warm=False, cached=cached)

    def _retry_translate(self) -> None:
        """重试上一次失败的句子翻译。"""
        if self._last_translation_text:
            self._translate_selection(self._last_translation_text)

    def _copy_translation(self) -> None:
        """复制当前句段译文。"""
        if self._last_translation_zh:
            self._copy_text(self._last_translation_zh, "已复制译文")

    # ------------------------------------------------------------------
    # 全文翻译
    # ------------------------------------------------------------------
    def _init_full_state(self, article: Article) -> None:
        """
        根据文章初始化全文译文状态（内置参考译文直接就绪）。

        @param article 文章对象
        @author user-lwl
        @date 2026-12-17
        """
        paragraphs: list[str | None] = []
        sources: list[str] = []
        for para in article.paragraphs:
            if article.is_builtin and para.zh:
                paragraphs.append(para.zh)
                sources.append("参考译文")
            else:
                paragraphs.append(None)
                sources.append("")
        self.full_article_id = article.id
        self.full_paragraphs = paragraphs
        self.full_sources = sources
        self.full_loading = False
        self.full_error = ""
        self.full_done_count = 0
        self.full_total_pending = 0
        self.full_cancel_event = None
        self._init_full_title_state(article)
        self._update_full_controls()
        self._render_full_translation(preserve_scroll=False)
        if self._current_tab == TAB_FULL:
            self._ensure_full_title_translation()

    def _init_full_title_state(self, article: Article) -> None:
        """
        重置当前文章的标题译文状态；标题不含英文时视为无需翻译。

        @param article 文章对象
        @author user-lwl
        @date 2026-12-17
        """
        self.full_title_generation += 1
        if self.full_title_cancel_event is not None:
            self.full_title_cancel_event.set()
        self.full_title_cancel_event = None
        self.full_title_zh = None
        self.full_title_source = ""
        self.full_title_loading = False
        self.full_title_error = ""
        title = " ".join(article.display_title().split()).strip()
        has_english = any(("a" <= ch.lower() <= "z") for ch in title)
        if not title or not has_english:
            self.full_title_zh = ""

    def _ensure_full_title_translation(self) -> None:
        """
        确保当前文章的标题译文已生成或正在生成（独立于段落计数与翻译按钮）。

        @author user-lwl
        @date 2026-12-17
        """
        article = self.current_article
        if article is None or self.full_article_id != article.id:
            return
        if self.full_title_zh is not None or self.full_title_loading:
            return
        title = " ".join(article.display_title().split()).strip()
        if not title:
            self.full_title_zh = ""
            return
        self.full_title_generation += 1
        gen = self.full_title_generation
        self.full_title_loading = True
        self.full_title_error = ""
        self.full_title_cancel_event = threading.Event()
        self._render_full_translation(preserve_scroll=True)
        self._update_full_controls()
        worker = TranslateWorker(self.translator, title, cancel_event=self.full_title_cancel_event)
        worker.signals.done.connect(
            lambda zh, provider, cached, error, g=gen: self._on_full_title_done(g, zh, provider, cached, error)
        )
        self._start_worker(worker)

    def _on_full_title_done(self, generation: int, zh: str, provider: str, cached: bool, error: str) -> None:
        """
        标题翻译完成回调。

        @param generation 标题翻译代次
        @param zh 标题译文
        @param provider 翻译通道
        @param cached 是否命中缓存
        @param error 错误信息
        @author user-lwl
        @date 2026-12-17
        """
        if generation != self.full_title_generation:
            return
        article = self.current_article
        if article is None or self.full_article_id != article.id:
            return
        self.full_title_loading = False
        self.full_title_cancel_event = None
        if error or not zh:
            self.full_title_error = error or "标题翻译失败"
            self._render_full_translation(preserve_scroll=True)
            return
        self.full_title_zh = zh
        self.full_title_source = provider + (" · 缓存" if cached else "")
        self.full_title_error = ""
        self._render_full_translation(preserve_scroll=True)
        self._update_full_controls()

    def _pending_full_items(self) -> list[tuple[int, str]]:
        """返回尚未翻译的段落列表 [(索引, 英文原文), ...]。"""
        article = self.current_article
        if article is None or self.full_article_id != article.id:
            return []
        return [(i, para.en) for i, para in enumerate(article.paragraphs) if not self.full_paragraphs[i]]

    def _on_translate_all_clicked(self) -> None:
        """快捷键 Ctrl+T / 右键菜单：切换到全文译文页，必要时开始生成。"""
        self._set_right_tab(TAB_FULL)
        if self.current_article is None:
            return
        if not self.full_loading and self._pending_full_items():
            self._start_full_translation()

    def _on_full_action_clicked(self) -> None:
        """全文页主按钮：生成/继续翻译，或停止正在进行的任务。"""
        if self.full_loading:
            if self.full_cancel_event is not None:
                self.full_cancel_event.set()
                self.full_hint.setText("正在停止翻译，请稍候…")
            return
        self._start_full_translation()

    def _start_full_translation(self) -> None:
        """
        启动全文逐段翻译后台任务。

        @author user-lwl
        @date 2026-12-17
        """
        article = self.current_article
        if article is None or self.full_loading:
            return
        self._ensure_full_title_translation()
        pending = self._pending_full_items()
        if not pending:
            self._update_full_controls()
            return
        self._set_right_tab(TAB_FULL)
        self.full_loading = True
        self.full_error = ""
        self.full_done_count = 0
        self.full_total_pending = len(pending)
        self.full_cancel_event = threading.Event()
        self.full_generation += 1
        gen = self.full_generation
        self._update_full_controls()
        self.full_stack.setCurrentWidget(self.full_browser)
        self._render_full_translation(preserve_scroll=False)
        worker = FullTranslationWorker(self.translator, pending, self.full_cancel_event)
        worker.signals.paragraph.connect(
            lambda index, done, total, text, provider, g=gen: self._on_full_paragraph(g, index, done, total, text, provider)
        )
        worker.signals.failed.connect(
            lambda message, index, done, total, g=gen: self._on_full_failed(g, message, index, done, total)
        )
        worker.signals.cancelled.connect(lambda g=gen: self._on_full_cancelled(g))
        worker.signals.finished.connect(lambda g=gen: self._on_full_finished(g))
        self._start_worker(worker)

    def _on_full_paragraph(self, generation: int, index: int, done: int, total: int, text: str, provider: str) -> None:
        """
        收到某段译文后增量更新全文页面。

        @param generation 全文任务代次
        @param index 段落索引
        @param done 已完成段落数
        @param total 待翻译段落总数
        @param text 译文
        @param provider 翻译通道
        @author user-lwl
        @date 2026-12-17
        """
        if generation != self.full_generation:
            return
        if not (0 <= index < len(self.full_paragraphs)):
            return
        self.full_paragraphs[index] = text
        self.full_sources[index] = provider
        self.full_done_count = done
        self.full_total_pending = total
        self._render_full_translation(preserve_scroll=True)
        self._update_full_controls()

    def _on_full_failed(self, generation: int, message: str, index: int, done: int, total: int) -> None:
        """
        全文翻译中某段失败的回调。

        @param generation 全文任务代次
        @param message 错误信息
        @param index 失败段落索引
        @param done 已完成数
        @param total 总数
        @author user-lwl
        @date 2026-12-17
        """
        if generation != self.full_generation:
            return
        self.full_loading = False
        self.full_done_count = done
        self.full_total_pending = total
        self.full_error = f"第 {index + 1} 段翻译失败：{message}"
        self._update_full_controls()

    def _on_full_cancelled(self, generation: int) -> None:
        """全文翻译被用户停止的回调。"""
        if generation != self.full_generation:
            return
        self.full_loading = False
        self.full_cancel_event = None
        self.full_error = ""
        self._update_full_controls()

    def _on_full_finished(self, generation: int) -> None:
        """全文翻译任务结束回调（正常完成或异常结束）。"""
        if generation != self.full_generation:
            return
        if self.full_loading:
            self.full_loading = False
            self.full_cancel_event = None
        self._update_full_controls()

    def _update_full_controls(self) -> None:
        """
        刷新全文译文页的状态文字、进度条、按钮可见性与内容区。

        @author user-lwl
        @date 2026-12-17
        """
        article = self.current_article
        if article is None or self.full_article_id != article.id:
            return
        total_paragraphs = len(article.paragraphs)
        done = sum(1 for p in self.full_paragraphs if p)
        all_done = done >= total_paragraphs and total_paragraphs > 0
        self.full_status.setText(f"全文译文 · 已译 {done}/{total_paragraphs} 段")
        self.full_copy_btn.setEnabled(done > 0 or bool(self.full_title_zh))

        # 提示与错误
        if self.full_error:
            self.full_hint.setStyleSheet(f"color:{theme.DANGER};")
            self.full_hint.setText(self.full_error)
            self.full_hint.show()
        else:
            self.full_hint.setStyleSheet("")
            if self.full_loading:
                hint = f"正在逐段翻译（{self.full_done_count}/{self.full_total_pending}）… 可点击“停止”保留已译内容。"
            elif all_done:
                if all(src == "参考译文" for src in self.full_sources):
                    hint = "内置参考译文已就绪，离线即可查看。点击任意译文段落，可在正文中高亮定位对应英文原段。"
                else:
                    hint = "译文已全部生成，点击任意译文段落可在正文中高亮定位对应英文原段；点击“复制译文”可复制全部中文译文。"
            elif done > 0:
                hint = "已完成部分段落，可点击“继续翻译”处理剩余段落；点击译文段落可在正文中定位原段。"
            else:
                hint = "点击“生成全文译文”，使用本地离线引擎按段落生成中文译文；点击译文段落可在正文中定位英文原段。"
            self.full_hint.setText(hint)
            self.full_hint.show()

        # 进度条与主按钮
        if self.full_loading:
            self.full_progress.show()
            self.full_progress.setRange(0, max(1, self.full_total_pending))
            self.full_progress.setValue(min(self.full_done_count, self.full_total_pending))
            self.full_action_btn.setText("停止")
            self.full_action_btn.setObjectName("DangerOutlineButton")
            self.full_action_btn.setIcon(icons.get_icon("close", theme.DANGER, 14))
            self.full_action_btn.setIconSize(QSize(14, 14))
            self.full_action_btn.setVisible(True)
            self.full_action_btn.setEnabled(True)
        else:
            self.full_progress.hide()
            self.full_action_btn.setObjectName("SecondaryButton")
            if all_done:
                self.full_action_btn.setVisible(False)
            else:
                self.full_action_btn.setText("继续翻译" if done > 0 else "生成全文译文")
                self.full_action_btn.setIcon(icons.get_icon("translate", theme.ACCENT_DARK, 14))
                self.full_action_btn.setIconSize(QSize(14, 14))
                self.full_action_btn.setVisible(True)
                self.full_action_btn.setEnabled(True)
        self._repolish(self.full_action_btn)

        # 内容区状态
        if done == 0 and not self.full_loading:
            self.full_stack.setCurrentWidget(self.full_empty)
            self.full_empty_btn.setVisible(not bool(self.full_error))
            if self.current_article is not None and self.current_article.is_user:
                self.full_empty.set_hint("导入的文章暂无参考译文。点击“生成全文译文”，按段落使用本地离线引擎生成中文译文，完成后可复制全部译文。")
            else:
                self.full_empty.set_hint("点击“生成全文译文”，按段落使用本地离线引擎生成中文译文；点击译文段落可在正文中高亮定位英文原段。")
        else:
            self.full_stack.setCurrentWidget(self.full_browser)

    def _render_full_translation(self, preserve_scroll: bool = True) -> None:
        """
        渲染全文译文浏览器 HTML。

        @param preserve_scroll 是否保持滚动位置
        @author user-lwl
        @date 2026-12-17
        """
        article = self.current_article
        if article is None or self.full_article_id != article.id:
            return
        bar = self.full_browser.verticalScrollBar()
        old_value = bar.value() if preserve_scroll else 0
        if self.full_title_loading:
            title_pending = "翻译中…"
        elif self.full_title_error:
            title_pending = "标题翻译失败"
        else:
            title_pending = "待翻译…"
        html = render_full_translation_html(
            article,
            self.full_paragraphs,
            self.font_px,
            title_zh=self.full_title_zh,
            title_pending_text=title_pending,
        )
        self.full_browser.setHtml(html)
        trans_px = max(15, self.font_px - 1)
        src_px = max(13, self.font_px - 5)
        apply_full_translation_typography(self.full_browser.document(), src_px, trans_px)
        # 建立译文文档块与段落索引的映射（第 0 块为标题译文，其余依次对应各段）
        self._full_block_to_para = {}
        self._full_para_to_block = {}
        doc = self.full_browser.document()
        block = doc.begin()
        if block.isValid():
            block = block.next()
        para_index = 0
        while block.isValid():
            number = block.blockNumber()
            self._full_block_to_para[number] = para_index
            self._full_para_to_block[para_index] = number
            para_index += 1
            block = block.next()
        bar.setValue(min(old_value, bar.maximum()) if preserve_scroll else 0)
        if self._linked_para_index >= 0:
            self._highlight_linked_paragraph(self._linked_para_index, scroll=False)

    @staticmethod
    def _make_block_extra_selection(document, block_number: int, color: str) -> QTextEdit.ExtraSelection | None:
        """
        为文档指定块创建整段背景高亮的 ExtraSelection。

        @param document QTextDocument 对象
        @param block_number 块序号（从 0 开始）
        @param color 高亮背景色
        @return ExtraSelection；块不存在时返回 None
        @author user-lwl
        @date 2026-12-17
        """
        block = document.findBlockByNumber(block_number)
        if not block.isValid():
            return None
        selection = QTextEdit.ExtraSelection()
        cursor = QTextCursor(document)
        cursor.setPosition(block.position())
        end = block.position() + max(0, block.length() - 1)
        if end > cursor.position():
            cursor.setPosition(end, QTextCursor.KeepAnchor)
        fmt = QTextCharFormat()
        fmt.setBackground(QColor(color))
        selection.cursor = cursor
        selection.format = fmt
        return selection

    def _clear_link_highlights(self) -> None:
        """
        清除正文与全文译文区中因段落联动产生的高亮。

        @author user-lwl
        @date 2026-12-17
        """
        self.browser.setExtraSelections([])
        self.full_browser.setExtraSelections([])

    def _on_full_browser_mouse_release(self, pos: QPoint) -> None:
        """
        点击/双击全文译文段落时，定位并高亮中间正文的对应英文段落。

        @param pos 译文区视口坐标
        @author user-lwl
        @date 2026-12-17
        """
        article = self.current_article
        if article is None or self.full_article_id != article.id:
            return
        cursor = self.full_browser.cursorForPosition(pos)
        para_index = self._full_block_to_para.get(cursor.block().blockNumber())
        if para_index is None:
            return
        self._highlight_linked_paragraph(para_index, scroll=True)

    def _highlight_linked_paragraph(self, para_index: int, scroll: bool = True) -> None:
        """
        高亮译文段落及其在中间正文中对应的英文段落，并可滚动正文到该段。

        @param para_index 段落索引（从 0 开始）
        @param scroll 是否滚动中间正文到对应段落
        @author user-lwl
        @date 2026-12-17
        """
        article = self.current_article
        if article is None or self.full_article_id != article.id:
            return
        if not (0 <= para_index < len(article.paragraphs)):
            return
        self._linked_para_index = para_index
        middle_selection = self._make_block_extra_selection(self.browser.document(), para_index, "#FFE8A3")
        self.browser.setExtraSelections([middle_selection] if middle_selection is not None else [])
        full_sels: list[QTextEdit.ExtraSelection] = []
        full_block = self._full_para_to_block.get(para_index)
        if full_block is not None:
            full_selection = self._make_block_extra_selection(self.full_browser.document(), full_block, theme.ACCENT_SOFT)
            if full_selection is not None:
                full_sels.append(full_selection)
        self.full_browser.setExtraSelections(full_sels)
        if scroll:
            block = self.browser.document().findBlockByNumber(para_index)
            if block.isValid():
                rect = self.browser.document().documentLayout().blockBoundingRect(block)
                bar = self.browser.verticalScrollBar()
                view_h = max(1, self.browser.viewport().height())
                target = int(rect.top()) - max(12, (view_h - int(rect.height())) // 2)
                bar.setValue(max(0, min(target, bar.maximum())))

    def _copy_full_translation(self) -> None:
        """复制文章标题译文与全部已生成的中文段落译文。"""
        article = self.current_article
        if article is None or self.full_article_id != article.id:
            return
        zh_parts: list[str] = []
        if self.full_title_zh:
            zh_parts.append(self.full_title_zh)
        zh_parts.extend(p for p in self.full_paragraphs if p)
        if not zh_parts:
            self.show_toast("还没有可复制的译文", error=True)
            return
        self._copy_text("\n\n".join(zh_parts), "已复制全部译文")

    def _on_full_browser_context_menu(self, pos: QPoint) -> None:
        """全文译文区右键菜单。"""
        menu = QMenu(self)
        cursor = self.full_browser.textCursor()
        copy_sel = menu.addAction(icons.get_icon("copy", theme.TEXT_SECONDARY, 15), "复制选中内容")
        copy_sel.setEnabled(cursor.hasSelection())
        copy_all_zh = menu.addAction(icons.get_icon("copy", theme.TEXT_SECONDARY, 15), "复制全部中文译文")
        menu.addSeparator()
        select_all = menu.addAction("全选")
        chosen = menu.exec_(self.full_browser.viewport().mapToGlobal(pos))
        if chosen == copy_sel:
            text = cursor.selectedText().replace("\u2029", "\n").strip()
            if text:
                self._copy_text(text, "已复制选中内容")
        elif chosen == copy_all_zh:
            self._copy_full_translation()
        elif chosen == select_all:
            self.full_browser.selectAll()

    # ------------------------------------------------------------------
    # 文章阅读区右键菜单
    # ------------------------------------------------------------------
    def _on_browser_context_menu(self, pos: QPoint) -> None:
        """
        文章阅读区右键菜单：复制、查词/翻译、加入生词本。

        @param pos 鼠标位置
        @author user-lwl
        @date 2026-12-17
        """
        cursor = self.browser.textCursor()
        raw = cursor.selectedText() if cursor.hasSelection() else ""
        kind, text = classify_selection(raw)
        menu = QMenu(self)
        copy_action = menu.addAction(icons.get_icon("copy", theme.TEXT_SECONDARY, 15), "复制")
        copy_action.setEnabled(kind != "empty")
        lookup_action = None
        if kind == "word":
            lookup_action = menu.addAction(icons.get_icon("book", theme.ACCENT, 15), f"查词典：{text}")
        elif kind in ("phrase", "sentence"):
            lookup_action = menu.addAction(icons.get_icon("translate", theme.ACCENT, 15), "翻译选区")
        menu.addSeparator()
        select_all_action = menu.addAction("全选文章")
        translate_all_action = menu.addAction(icons.get_icon("translate", theme.TEXT_SECONDARY, 15), "查看全文译文")

        chosen = menu.exec_(self.browser.viewport().mapToGlobal(pos))
        if chosen is None:
            return
        if chosen == copy_action and kind != "empty":
            self._copy_text(raw.replace("\u2029", "\n\n").strip(), "已复制")
        elif lookup_action is not None and chosen == lookup_action:
            self._handle_selection(kind, text)
        elif chosen == select_all_action:
            self.browser.selectAll()
        elif chosen == translate_all_action:
            self._on_translate_all_clicked()

    def _on_title_context_menu(self, pos: QPoint) -> None:
        """
        文章标题区右键菜单：复制、查词/翻译、全选标题。

        @param pos 鼠标位置
        @author user-lwl
        @date 2026-12-17
        """
        raw = self.article_title.selectedText() if self.article_title.hasSelectedText() else ""
        kind, text = classify_selection(raw)
        menu = QMenu(self)
        copy_action = menu.addAction(icons.get_icon("copy", theme.TEXT_SECONDARY, 15), "复制")
        copy_action.setEnabled(kind != "empty")
        lookup_action = None
        if kind == "word":
            lookup_action = menu.addAction(icons.get_icon("book", theme.ACCENT, 15), f"查词典：{text}")
        elif kind in ("phrase", "sentence"):
            lookup_action = menu.addAction(icons.get_icon("translate", theme.ACCENT, 15), "翻译选区")
        menu.addSeparator()
        select_all_action = menu.addAction("全选标题")

        chosen = menu.exec_(self.article_title.mapToGlobal(pos))
        if chosen is None:
            return
        if chosen == copy_action and kind != "empty":
            self._copy_text(raw.replace("\u2029", "\n").strip(), "已复制")
        elif lookup_action is not None and chosen == lookup_action:
            self._handle_selection(kind, text)
        elif chosen == select_all_action:
            self.article_title.setSelection(0, len(self.article_title.text()))

    # ------------------------------------------------------------------
    # 生词本
    # ------------------------------------------------------------------
    def _update_vocab_badge(self) -> None:
        """更新页签上的生词数量。"""
        count = self.data.vocab.count()
        button = self.tab_buttons[TAB_VOCAB]
        button.setText(f"生词本 {count}" if count else "生词本")

    def _refresh_vocab_page(self) -> None:
        """
        重建生词本页面卡片列表。

        @author user-lwl
        @date 2026-12-17
        """
        self._clear_layout(self.vocab_list_layout)
        entries = self.data.vocab.entries()
        count = len(entries)
        self.vocab_summary.setText(f"我的生词 · {count} 个")
        self.vocab_clear_btn.setEnabled(count > 0)
        if not entries:
            empty = EmptyState(
                "词",
                "还没有生词",
                "在“划词精读”中查到单词后，点击“加入生词本”，就能在这里集中复习。",
                "EmptyGlyphBlue",
            )
            self.vocab_list_layout.addWidget(empty)
            self.vocab_list_layout.addStretch(1)
            return
        for entry in entries:
            word = str(entry.get("word") or "")
            card = QFrame()
            card.setObjectName("Card")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(13, 11, 11, 11)
            card_layout.setSpacing(4)
            top_row = QHBoxLayout()
            top_row.setSpacing(6)
            word_label = QLabel(word)
            word_label.setObjectName("VocabWord")
            word_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            top_row.addWidget(word_label)
            phonetic = str(entry.get("phonetic") or "")
            if phonetic:
                phonetic_label = QLabel(phonetic)
                phonetic_label.setObjectName("DictPhonetic")
                top_row.addWidget(phonetic_label)
            top_row.addStretch(1)
            view_btn = QPushButton("查看")
            view_btn.setObjectName("LinkButton")
            view_btn.setCursor(Qt.PointingHandCursor)
            view_btn.setToolTip("查看释义并回到划词精读")
            view_btn.clicked.connect(lambda checked=False, w=word: self._lookup_word(w))
            remove_btn = QPushButton("移除")
            remove_btn.setObjectName("DangerGhostButton")
            remove_btn.setCursor(Qt.PointingHandCursor)
            remove_btn.clicked.connect(lambda checked=False, w=word: self._remove_vocab(w))
            top_row.addWidget(view_btn)
            top_row.addWidget(remove_btn)
            card_layout.addLayout(top_row)
            meaning_text = render_vocab_meaning_html(str(entry.get("translation") or "")) or "暂无释义"
            meaning_label = QLabel(short_text(meaning_text, 96))
            meaning_label.setObjectName("VocabMeaning")
            meaning_label.setWordWrap(True)
            meaning_label.setToolTip(meaning_text if len(meaning_text) <= 600 else meaning_text[:600] + "…")
            card_layout.addWidget(meaning_label)
            title = str(entry.get("article_title") or "")
            added_at = str(entry.get("added_at") or "")
            meta_parts = []
            if title:
                meta_parts.append(f"来自：{short_text(title, 30)}")
            if added_at:
                meta_parts.append(added_at[:16])
            if meta_parts:
                meta_label = QLabel(" · ".join(meta_parts))
                meta_label.setObjectName("VocabMeta")
                meta_label.setWordWrap(True)
                card_layout.addWidget(meta_label)
            self.vocab_list_layout.addWidget(card)
        self.vocab_list_layout.addStretch(1)

    def _remove_vocab(self, word: str) -> None:
        """
        移出生词条目并刷新相关界面。

        @param word 单词
        @author user-lwl
        @date 2026-12-17
        """
        if self.data.vocab.remove(word):
            self.show_toast(f"已移出生词本：{word}")
            self._update_dict_word_ui()
            self._update_vocab_badge()
            self._refresh_vocab_page()

    def _clear_vocab(self) -> None:
        """确认后清空生词本。"""
        if self.data.vocab.count() == 0:
            return
        answer = QMessageBox.question(
            self,
            "清空生词本",
            f"确定要清空全部 {self.data.vocab.count()} 个生词吗？此操作不可撤销。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer == QMessageBox.Yes:
            self.data.vocab.clear()
            self._update_dict_word_ui()
            self._update_vocab_badge()
            self._refresh_vocab_page()
            self.show_toast("生词本已清空")

    # ------------------------------------------------------------------
    # 后台任务管理
    # ------------------------------------------------------------------
    def _start_worker(self, worker: Any) -> None:
        """
        将任务加入线程池并跟踪生命周期。

        @param worker QRunnable 任务对象
        @author user-lwl
        @date 2026-12-17
        """
        self._workers.add(worker)
        try:
            worker.signals.finished.connect(lambda *_, w=worker: self._workers.discard(w))
        except Exception:
            pass
        self.pool.start(worker)

    # ------------------------------------------------------------------
    # 导入、编辑、删除
    # ------------------------------------------------------------------
    def _import_articles(self) -> None:
        """打开文件选择框并批量导入文章。"""
        start_dir = self._import_dir if self._import_dir and Path(self._import_dir).is_dir() else str(Path.home())
        paths, _ = QFileDialog.getOpenFileNames(self, "导入文章（可多选）", start_dir, FILE_DIALOG_FILTER)
        if not paths:
            return
        self._import_paths(paths)

    def _import_paths(self, paths: list[str]) -> None:
        """
        解析并导入指定文件路径列表。

        @param paths 文件路径列表
        @author user-lwl
        @date 2026-12-17
        """
        if self._active_import_progress is not None:
            self.show_toast("正在导入上一批文件，请稍候…")
            return
        valid: list[str] = []
        invalid_results: list[dict[str, Any]] = []
        for raw_path in paths:
            path = Path(raw_path)
            ext = path.suffix.lower().lstrip(".")
            if ext not in SUPPORTED_EXTENSIONS:
                invalid_results.append({"path": str(path), "doc": None, "error": f"暂不支持的文件格式：.{ext or '未知'}（支持 txt、md、docx、doc、pdf）"})
            else:
                valid.append(str(path))
        if not valid:
            self._show_import_results(invalid_results)
            return
        self._import_dir = str(Path(valid[0]).parent)
        try:
            self.data.settings.set("last_import_dir", self._import_dir)
        except Exception:
            pass

        progress = QProgressDialog("正在解析文章…", "", 0, len(valid), self)
        progress.setWindowTitle("导入文章")
        progress.setWindowModality(Qt.WindowModal)
        progress.setCancelButton(None)
        progress.setMinimumDuration(0)
        progress.setMinimumWidth(360)
        progress.setValue(0)
        progress.show()
        self._active_import_progress = progress

        worker = ImportWorker(valid)
        worker.signals.file_done.connect(
            lambda index, path, doc, error, p=progress, total=len(valid): self._on_import_file_done(p, total, index, path, doc, error)
        )
        worker.signals.finished.connect(lambda results, p=progress, inv=list(invalid_results): self._on_import_finished(results, inv, p))
        self._start_worker(worker)

    def _on_import_file_done(self, progress: QProgressDialog, total: int, index: int, path: str, doc: Any, error: str) -> None:
        """导入进度更新。"""
        try:
            if not progress.wasCanceled():
                progress.setLabelText(f"正在处理：{short_text(Path(path).name, 28)}（{index + 1}/{total}）")
                progress.setValue(index + 1)
        except RuntimeError:
            pass

    def _on_import_finished(self, results: list[dict[str, Any]], invalid_results: list[dict[str, Any]], progress: QProgressDialog) -> None:
        """
        全部文件解析完成后的入库与界面刷新。

        @param results 解析结果列表
        @param invalid_results 格式不支持等前置失败项
        @param progress 进度对话框
        @author user-lwl
        @date 2026-12-17
        """
        try:
            progress.close()
            progress.deleteLater()
        except RuntimeError:
            pass
        self._active_import_progress = None
        all_results = list(results) + list(invalid_results)
        added_ids: list[str] = []
        final_results: list[dict[str, Any]] = []
        for item in results:
            doc = item.get("doc")
            if doc is None:
                final_results.append(item)
                continue
            try:
                article = self.data.library.add_user_article(
                    doc.title,
                    doc.paragraphs,
                    original_filename=doc.original_filename,
                    format=doc.format,
                )
                added_ids.append(article.id)
                final_results.append(item)
            except Exception as exc:
                final_results.append({"path": item.get("path"), "doc": None, "error": f"保存文章失败：{exc}"})
        final_results.extend(invalid_results)
        failed = [r for r in final_results if r.get("doc") is None]
        if added_ids:
            self.search_edit.blockSignals(True)
            self.search_edit.clear()
            self.search_edit.blockSignals(False)
            self._refresh_tree()
            self._select_tree_article(added_ids[0])
        if failed:
            self._show_import_results(final_results)
        elif added_ids:
            self.show_toast(f"已成功导入 {len(added_ids)} 篇文章")
        else:
            self._show_import_results(final_results)

    def _show_import_results(self, results: list[dict[str, Any]]) -> None:
        """显示导入结果对话框。"""
        dialog = ImportResultDialog(self, results)
        dialog.exec_()

    def _edit_current_article(self) -> None:
        """编辑当前用户文章。"""
        article = self.current_article
        if article is None:
            return
        if not article.is_user:
            self.show_toast("内置文章为只读内容，不能修改", error=True)
            return
        self._edit_article_by_id(article.id)

    def _edit_article_by_id(self, article_id: str) -> None:
        """
        打开编辑对话框并保存指定用户文章。

        @param article_id 用户文章 ID
        @author user-lwl
        @date 2026-12-17
        """
        article = self.data.library.get(article_id)
        if article is None or not article.is_user:
            return
        dialog = EditArticleDialog(
            self,
            article.title,
            paragraphs_to_text([p.en for p in article.paragraphs]),
            article.original_filename,
        )
        if dialog.exec_() != QDialog.Accepted:
            return
        try:
            updated = self.data.library.update_user_article(article.id, dialog.result_title, dialog.result_paragraphs)
        except (PermissionError, KeyError, ValueError) as exc:
            QMessageBox.warning(self, "保存失败", str(exc))
            return
        except Exception as exc:
            QMessageBox.warning(self, "保存失败", f"保存文章时出错：{exc}")
            return
        was_current = self.current_article is not None and self.current_article.id == article_id
        self._refresh_tree()
        if was_current:
            self._load_article(updated.id, switch_to_tab=False)
        self.show_toast("文章已更新")

    def _delete_current_article(self) -> None:
        """删除当前用户文章。"""
        article = self.current_article
        if article is None:
            return
        if not article.is_user:
            self.show_toast("内置文章为只读内容，不能删除", error=True)
            return
        self._delete_user_article(article.id)

    def _delete_user_article(self, article_id: str) -> None:
        """
        确认并删除指定用户文章，必要时切换到其他文章。

        @param article_id 用户文章 ID
        @author user-lwl
        @date 2026-12-17
        """
        article = self.data.library.get(article_id)
        if article is None or not article.is_user:
            return
        answer = QMessageBox.question(
            self,
            "删除文章",
            f"确定要删除《{short_text(article.title, 40)}》吗？删除后无法恢复。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        was_current = self.current_article is not None and self.current_article.id == article_id
        try:
            self.data.library.delete_user_article(article_id)
        except (KeyError, OSError) as exc:
            QMessageBox.warning(self, "删除失败", str(exc))
            return
        except Exception as exc:
            QMessageBox.warning(self, "删除失败", f"删除文章时出错：{exc}")
            return
        self._refresh_tree()
        if was_current:
            users = self.data.library.user_articles
            if users:
                target_id = users[0].id
            else:
                builtin = self.data.library.builtin_articles
                target_id = builtin[0].id if builtin else ""
            if target_id:
                # 搜索过滤生效时先清空过滤，保证自动切换的新文章在目录树中可见
                if self.search_edit.text():
                    self.search_edit.clear()
                self._load_article(target_id)
            self._select_tree_article(target_id)
        self.show_toast("文章已删除")

    # ------------------------------------------------------------------
    # 设置 / 关于 / 拖拽 / 关闭
    # ------------------------------------------------------------------
    def _open_settings(self) -> None:
        """打开设置对话框并在保存后应用设置。"""
        dialog = SettingsDialog(self, self.data)
        if dialog.exec_() == QDialog.Accepted:
            self._apply_settings_from_store()
            self.show_toast("设置已保存")

    def _apply_settings_from_store(self) -> None:
        """从存储读取设置并应用到界面。"""
        self.auto_lookup = bool(self.data.settings.get("auto_lookup", True))
        mode = str(self.data.settings.get("translation_mode", "offline"))
        try:
            self.translator.set_mode(mode)
        except Exception:
            pass
        try:
            new_size = int(self.data.settings.get("article_font_size", DEFAULT_FONT_PX))
        except (TypeError, ValueError):
            new_size = DEFAULT_FONT_PX
        self._apply_font_size(new_size, persist=False)
        self.font_label.setText(str(self.font_px))

    def _open_about(self) -> None:
        """打开关于对话框。"""
        dialog = AboutDialog(self, self.data)
        dialog.exec_()

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        """允许拖入支持格式的文件。"""
        mime = event.mimeData()
        if mime.hasUrls():
            for url in mime.urls():
                if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower().lstrip(".") in SUPPORTED_EXTENSIONS:
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event) -> None:  # noqa: N802
        """处理拖入的文件并触发导入。"""
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if paths:
            event.acceptProposedAction()
            self._import_paths(paths)

    def closeEvent(self, event) -> None:  # noqa: N802
        """关闭窗口时保存窗口尺寸、停止后台任务并释放资源。"""
        pool_idle = False
        try:
            # 作废后台任务代次，避免关闭过程中迟到的回调再操作界面
            self.full_generation += 1
            self.full_title_generation += 1
            self.trans_generation += 1
            if self.full_cancel_event is not None:
                self.full_cancel_event.set()
            if self.full_title_cancel_event is not None:
                self.full_title_cancel_event.set()
            # 等待后台翻译任务退出后再释放翻译引擎，避免工作线程访问已关闭的模型
            pool_idle = bool(self.pool.waitForDone(3000))
            if not self.isMaximized() and not self.isFullScreen():
                self.data.settings.update(window_width=self.width(), window_height=self.height())
        except Exception:
            pool_idle = False
        if pool_idle:
            try:
                self.dictionary.close()
            except Exception:
                pass
            try:
                self.translator.close()
            except Exception:
                pass
        super().closeEvent(event)
