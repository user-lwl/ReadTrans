# -*- coding: utf-8 -*-
"""
界面主题与字体管理。

定义统一的配色、字体选择与全局 Qt 样式表，保证不同 Windows 版本与 DPI 下
界面风格一致、文字清晰易读。

作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

from PyQt5.QtGui import QFont, QFontDatabase
from PyQt5.QtWidgets import QApplication

from ..paths import resource_path

# 主题配色（暖纸色背景 + 墨绿主色 + 少量琥珀色点缀）
BG = "#F2F0EA"
PANEL = "#FAF9F6"
SIDEBAR = "#EEF0EA"
PAPER = "#FFFDF8"
SURFACE = "#FFFFFF"
BORDER = "#E5E1D7"
BORDER_STRONG = "#D3CEC2"
TEXT = "#1E2B2A"
TEXT_SECONDARY = "#5F6C68"
TEXT_MUTED = "#8C9692"
ACCENT = "#1E6B58"
ACCENT_HOVER = "#185748"
ACCENT_DARK = "#134638"
ACCENT_SOFT = "#E7F1ED"
ACCENT_LIGHT = "#C9E1D8"
GOLD = "#B8742A"
GOLD_SOFT = "#FBF1E3"
DANGER = "#B4453A"
DANGER_SOFT = "#FBEAE7"
SELECTION = "#BFE3D6"

# 初始化后由 detect_fonts() 填充
UI_FONT = "Microsoft YaHei UI"
UI_FONT_SEMIBOLD = "Microsoft YaHei UI"
ARTICLE_FONT = "Georgia"
ARTICLE_FONT_FALLBACK = "Cambria"


def detect_fonts(app: QApplication | None = None) -> None:
    """
    检测系统已安装字体并选择最合适的界面/文章字体。

    @param app 可选的 QApplication（保留参数以便未来扩展）
    @author user-lwl
    @date 2026-12-17
    """
    global UI_FONT, UI_FONT_SEMIBOLD, ARTICLE_FONT, ARTICLE_FONT_FALLBACK
    available = set(QFontDatabase().families())
    for name in ("Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", "PingFang SC", "Noto Sans CJK SC", "Arial"):
        if name in available:
            UI_FONT = name
            break
    for name in ("Segoe UI Semibold", "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI"):
        if name in available:
            UI_FONT_SEMIBOLD = name
            break
    for name in ("Georgia", "Cambria", "Noto Serif", "Times New Roman", "DejaVu Serif"):
        if name in available:
            ARTICLE_FONT = name
            break
    for name in ("Cambria", "Times New Roman", "Georgia", "DejaVu Serif"):
        if name in available:
            ARTICLE_FONT_FALLBACK = name
            break


def ui_font(size_pt: float = 10, bold: bool = False, family: str | None = None) -> QFont:
    """
    构造界面字体。

    @param size_pt 字号（磅）
    @param bold 是否加粗
    @param family 可选字体族，默认界面中文字体
    @return QFont 对象
    @author user-lwl
    @date 2026-12-17
    """
    font = QFont(family or UI_FONT)
    font.setPointSizeF(float(size_pt))
    if bold:
        font.setWeight(QFont.DemiBold)
    return font


def article_font(size_pt: float = 16, bold: bool = False) -> QFont:
    """
    构造英文文章字体（衬线体）。

    @param size_pt 字号（磅）
    @param bold 是否加粗
    @return QFont 对象
    @author user-lwl
    @date 2026-12-17
    """
    font = QFont(ARTICLE_FONT)
    font.setPointSizeF(float(size_pt))
    if bold:
        font.setWeight(QFont.Bold)
    font.setStyleStrategy(QFont.PreferAntialias)
    return font


def article_font_size_pt(font_px: int) -> float:
    """
    将文章正文字号（逻辑像素）换算为用于控制栏展示的磅值。

    @param font_px 逻辑像素字号
    @return 对应磅值（约）
    @author user-lwl
    @date 2026-12-17
    """
    return round(font_px * 0.75)


def build_stylesheet() -> str:
    """
    生成全局 QSS 样式表。

    @return 样式表字符串
    @author user-lwl
    @date 2026-12-17
    """
    # 数字微调框上下箭头使用随程序打包的 SVG 图标，保证在 Windows 各样式下都能正常显示
    spin_up_arrow = resource_path("arrow_up.svg").as_posix()
    spin_down_arrow = resource_path("arrow_down.svg").as_posix()
    return f"""
    * {{ outline: none; }}
    QWidget {{
        color: {TEXT};
        font-family: "{UI_FONT}";
        font-size: 10pt;
    }}
    QMainWindow, QDialog {{ background: {BG}; }}
    #Root {{ background: {BG}; }}

    /* ---------- 左侧栏 ---------- */
    #Sidebar {{
        background: {SIDEBAR};
        border-right: 1px solid {BORDER};
    }}
    #BrandTitle {{ font-size: 18pt; font-weight: 800; color: {TEXT}; }}
    #BrandSubtitle {{ font-size: 8.5pt; color: {TEXT_MUTED}; }}
    #SidebarSectionLabel {{ font-size: 9pt; font-weight: 700; color: {TEXT_SECONDARY}; padding: 2px 4px; }}
    #ImportButton {{
        background: #FFFFFF;
        border: 1px dashed {BORDER_STRONG};
        border-radius: 10px;
        padding: 9px 12px;
        color: {ACCENT};
        font-weight: 700;
    }}
    #ImportButton:hover {{ background: {ACCENT_SOFT}; border: 1px solid {ACCENT}; }}
    #ImportButton:pressed {{ background: {ACCENT_LIGHT}; }}
    QLineEdit {{
        background: #FFFFFF;
        border: 1px solid {BORDER};
        border-radius: 10px;
        padding: 8px 11px;
        selection-background-color: {SELECTION};
        selection-color: {TEXT};
    }}
    QLineEdit:focus {{ border: 1px solid {ACCENT}; }}
    QLineEdit#SearchInput {{ padding-left: 8px; }}
    QTreeWidget {{
        background: transparent;
        border: none;
        outline: 0;
        show-decoration-selected: 0;
        font-size: 9.5pt;
    }}
    QTreeWidget::item {{
        padding: 4px 2px;
        border-radius: 7px;
        color: {TEXT_SECONDARY};
    }}
    QTreeWidget::item:hover {{ background: rgba(30, 107, 88, 0.08); color: {TEXT}; }}
    QTreeWidget::item:selected {{ background: {ACCENT_SOFT}; color: {ACCENT_DARK}; }}
    QTreeWidget::branch {{ background: transparent; }}
    #SidebarFooter {{ border-top: 1px solid {BORDER}; }}
    #CopyrightLabel {{ color: {TEXT_MUTED}; font-size: 8.5pt; }}

    /* ---------- 按钮 ---------- */
    QPushButton {{
        background: #FFFFFF;
        border: 1px solid {BORDER_STRONG};
        border-radius: 9px;
        padding: 7px 14px;
        color: {TEXT};
        font-weight: 600;
    }}
    QPushButton:hover {{ background: #F5F2EC; border-color: #BDB7AA; }}
    QPushButton:pressed {{ background: #ECE8DF; }}
    QPushButton:disabled {{ color: {TEXT_MUTED}; background: #F3F1EC; border-color: {BORDER}; }}
    QPushButton:default {{ background: {ACCENT}; color: #FFFFFF; border: 1px solid {ACCENT}; }}
    QPushButton:default:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
    QPushButton:default:disabled {{ background: #B9CFC8; border-color: #B9CFC8; color: #F5FAF8; }}

    #PrimaryButton {{
        background: {ACCENT};
        color: #FFFFFF;
        border: 1px solid {ACCENT};
        border-radius: 10px;
        padding: 8px 15px;
        font-weight: 700;
    }}
    #PrimaryButton:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
    #PrimaryButton:pressed {{ background: {ACCENT_DARK}; }}
    #PrimaryButton:disabled {{ background: #B9CFC8; border-color: #B9CFC8; color: #F7FBFA; }}
    #SecondaryButton {{
        background: #FFFFFF;
        color: {ACCENT_DARK};
        border: 1px solid {ACCENT_LIGHT};
        border-radius: 9px;
        padding: 6px 12px;
        font-weight: 600;
    }}
    #SecondaryButton:hover {{ background: {ACCENT_SOFT}; border-color: {ACCENT}; }}
    #SecondaryButton:disabled {{ color: {TEXT_MUTED}; border-color: {BORDER}; background: #F5F3EE; }}
    #GhostButton {{
        background: transparent;
        color: {TEXT_SECONDARY};
        border: 1px solid transparent;
        border-radius: 8px;
        padding: 5px 8px;
        font-weight: 600;
    }}
    #GhostButton:hover {{ background: #E8E5DC; color: {TEXT}; }}
    #IconButton {{
        background: transparent;
        border: 1px solid transparent;
        border-radius: 9px;
        padding: 6px;
    }}
    #IconButton:hover {{ background: #E7E4DB; }}
    #IconButton:checked {{ background: {ACCENT_SOFT}; border: 1px solid {ACCENT_LIGHT}; }}
    #DangerGhostButton {{
        background: transparent;
        color: {DANGER};
        border: 1px solid transparent;
        border-radius: 8px;
        padding: 5px 8px;
        font-weight: 600;
    }}
    #DangerGhostButton:hover {{ background: {DANGER_SOFT}; }}
    #DangerOutlineButton {{
        background: #FFFFFF;
        color: {DANGER};
        border: 1px solid #E8C7C2;
        border-radius: 9px;
        padding: 6px 11px;
        font-weight: 600;
    }}
    #DangerOutlineButton:hover {{ background: {DANGER_SOFT}; border-color: {DANGER}; }}
    #LinkButton {{
        background: transparent;
        border: none;
        color: {ACCENT};
        padding: 2px 4px;
        font-weight: 600;
    }}
    #LinkButton:hover {{ color: {ACCENT_HOVER}; text-decoration: underline; }}

    /* ---------- 中间阅读区 ---------- */
    #TopBar {{ background: transparent; }}
    #Breadcrumb {{ color: {TEXT_SECONDARY}; font-size: 9.5pt; font-weight: 600; }}
    #PaperCard {{
        background: {PAPER};
        border: 1px solid {BORDER};
        border-radius: 16px;
    }}
    #ArticleTitle {{ color: {TEXT}; }}
    #ArticleMeta {{ color: {TEXT_MUTED}; font-size: 9.5pt; }}
    #LocationChip {{
        background: {ACCENT_SOFT};
        color: {ACCENT_DARK};
        border-radius: 9px;
        padding: 4px 10px;
        font-size: 9pt;
        font-weight: 700;
    }}
    #BuiltinBadge {{
        background: {GOLD_SOFT};
        color: #8A5A1F;
        border-radius: 9px;
        padding: 4px 9px;
        font-size: 8.5pt;
        font-weight: 700;
    }}
    #UserBadge {{
        background: #EBF0F8;
        color: #3F5E8C;
        border-radius: 9px;
        padding: 4px 9px;
        font-size: 8.5pt;
        font-weight: 700;
    }}
    QTextBrowser#ArticleBrowser {{
        background: transparent;
        border: none;
        selection-background-color: {SELECTION};
        selection-color: #13211E;
    }}

    /* ---------- 右侧精读面板 ---------- */
    #RightPanel {{
        background: {PANEL};
        border-left: 1px solid {BORDER};
    }}
    #SegmentedBar {{
        background: #ECE9E1;
        border-radius: 12px;
    }}
    #SegmentButton {{
        background: transparent;
        border: 1px solid transparent;
        border-radius: 9px;
        padding: 7px 6px;
        color: {TEXT_SECONDARY};
        font-weight: 600;
    }}
    #SegmentButton:hover {{ color: {TEXT}; }}
    #SegmentButton:checked {{
        background: #FFFFFF;
        color: {ACCENT_DARK};
        border: 1px solid #DFDCD3;
        font-weight: 700;
    }}
    #Card {{
        background: #FFFFFF;
        border: 1px solid {BORDER};
        border-radius: 14px;
    }}
    #CardTitle {{ font-size: 10.5pt; font-weight: 700; color: {TEXT}; }}
    #CardHint {{ color: {TEXT_MUTED}; font-size: 9pt; }}
    #DictWord {{ font-size: 19pt; font-weight: 800; color: {TEXT}; }}
    #DictPhonetic {{ font-size: 10pt; color: {TEXT_SECONDARY}; }}
    #SourceBadge {{
        background: {ACCENT_SOFT};
        color: {ACCENT_DARK};
        border-radius: 8px;
        padding: 2px 8px;
        font-size: 8.5pt;
        font-weight: 700;
    }}
    #SourceBadgeOnline {{
        background: {GOLD_SOFT};
        color: #8A5A1F;
        border-radius: 8px;
        padding: 2px 8px;
        font-size: 8.5pt;
        font-weight: 700;
    }}
    #TagChip {{
        background: #F3F0E9;
        color: {TEXT_SECONDARY};
        border-radius: 7px;
        padding: 2px 7px;
        font-size: 8.5pt;
        font-weight: 600;
    }}
    #TagChipAccent {{
        background: {ACCENT_SOFT};
        color: {ACCENT_DARK};
        border-radius: 7px;
        padding: 2px 7px;
        font-size: 8.5pt;
        font-weight: 700;
    }}
    #SentenceSource {{
        background: #F7F5EF;
        border-left: 3px solid {GOLD};
        border-radius: 6px;
        padding: 9px 11px;
        color: #46524F;
    }}
    #SentenceTranslation {{ color: {TEXT}; font-size: 11.5pt; }}
    #ErrorText {{ color: {DANGER}; font-size: 9.5pt; }}
    #EmptyGlyph {{
        background: {ACCENT_SOFT};
        color: {ACCENT};
        border-radius: 23px;
        font-size: 17pt;
        font-weight: 800;
    }}
    #EmptyGlyphGold {{ background: {GOLD_SOFT}; color: {GOLD}; border-radius: 23px; font-size: 17pt; font-weight: 800; }}
    #EmptyGlyphBlue {{ background: #EBF0F8; color: #3F5E8C; border-radius: 23px; font-size: 17pt; font-weight: 800; }}
    #EmptyTitle {{ font-size: 11pt; font-weight: 700; color: {TEXT_SECONDARY}; }}
    #EmptyHint {{ color: {TEXT_MUTED}; font-size: 9.5pt; }}
    #VocabWord {{ font-size: 12pt; font-weight: 700; color: {TEXT}; }}
    #VocabMeaning {{ color: {TEXT_SECONDARY}; font-size: 9.5pt; }}
    #VocabMeta {{ color: {TEXT_MUTED}; font-size: 8.5pt; }}

    /* ---------- 全文译文 ---------- */
    #FullBrowser {{
        background: transparent;
        border: none;
        selection-background-color: {SELECTION};
        selection-color: #13211E;
    }}
    QProgressBar {{
        background: #EAE6DD;
        border: none;
        border-radius: 3px;
        max-height: 6px;
        min-height: 6px;
        text-align: center;
    }}
    QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}

    /* ---------- 滚动条 ---------- */
    QScrollArea {{ background: transparent; border: none; }}
    #TransparentScroll, #TransparentScroll > QWidget > QWidget {{ background: transparent; border: none; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px 1px 2px 1px; }}
    QScrollBar::handle:vertical {{ background: #CFC9BC; border-radius: 4px; min-height: 30px; }}
    QScrollBar::handle:vertical:hover {{ background: #B4AC9C; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; background: none; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
    QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 1px 2px 1px 2px; }}
    QScrollBar::handle:horizontal {{ background: #CFC9BC; border-radius: 4px; min-width: 30px; }}
    QScrollBar::handle:horizontal:hover {{ background: #B4AC9C; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0px; background: none; }}
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: none; }}
    QAbstractScrollArea::corner {{ background: transparent; }}

    /* ---------- 菜单、提示、对话框 ---------- */
    QMenu {{
        background: #FFFFFF;
        border: 1px solid {BORDER};
        border-radius: 10px;
        padding: 6px;
    }}
    QMenu::item {{
        padding: 7px 22px 7px 12px;
        border-radius: 6px;
        color: {TEXT};
        font-weight: 500;
    }}
    QMenu::item:selected {{ background: {ACCENT_SOFT}; color: {ACCENT_DARK}; }}
    QMenu::item:disabled {{ color: {TEXT_MUTED}; }}
    QMenu::separator {{ height: 1px; background: {BORDER}; margin: 5px 8px; }}
    QToolTip {{
        background: #1F2B2A;
        color: #FFFFFF;
        border: 1px solid #1F2B2A;
        padding: 5px 8px;
        font-size: 9pt;
    }}
    #DialogTitle {{ font-size: 15pt; font-weight: 800; color: {TEXT}; }}
    #DialogSubtitle {{ color: {TEXT_MUTED}; font-size: 9.5pt; }}
    #FieldLabel {{ color: {TEXT_SECONDARY}; font-size: 9.5pt; font-weight: 700; }}
    QPlainTextEdit#Editor {{
        background: #FFFFFF;
        border: 1px solid {BORDER};
        border-radius: 10px;
        padding: 12px;
        selection-background-color: {SELECTION};
        selection-color: {TEXT};
    }}
    QPlainTextEdit#Editor:focus {{ border: 1px solid {ACCENT}; }}
    QSpinBox {{
        background: #FFFFFF;
        border: 1px solid {BORDER};
        border-radius: 8px;
        padding: 6px 30px 6px 8px;
        min-width: 70px;
        min-height: 20px;
        selection-background-color: {SELECTION};
        selection-color: {TEXT};
    }}
    QSpinBox:focus {{ border: 1px solid {ACCENT}; }}
    QSpinBox::up-button {{
        subcontrol-origin: border;
        subcontrol-position: top right;
        width: 22px;
        height: 15px;
        margin: 1px 1px 0 0;
        border-left: 1px solid {BORDER};
        border-top-right-radius: 8px;
        background: transparent;
    }}
    QSpinBox::down-button {{
        subcontrol-origin: border;
        subcontrol-position: bottom right;
        width: 22px;
        height: 15px;
        margin: 0 1px 1px 0;
        border-left: 1px solid {BORDER};
        border-bottom-right-radius: 8px;
        background: transparent;
    }}
    QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background: {ACCENT_SOFT}; }}
    QSpinBox::up-button:pressed, QSpinBox::down-button:pressed {{ background: {ACCENT_LIGHT}; }}
    QSpinBox::up-arrow {{
        image: url("{spin_up_arrow}");
        width: 10px;
        height: 10px;
    }}
    QSpinBox::down-arrow {{
        image: url("{spin_down_arrow}");
        width: 10px;
        height: 10px;
    }}
    #SettingsCard {{
        background: #FFFFFF;
        border: 1px solid {BORDER};
        border-radius: 12px;
    }}
    #InfoBanner {{
        background: {GOLD_SOFT};
        color: #7D551F;
        border: 1px solid #F0DCBF;
        border-radius: 10px;
        padding: 9px 11px;
        font-size: 9pt;
    }}
    #Toast {{
        background: #1F2B2A;
        color: #FFFFFF;
        border-radius: 10px;
        padding: 9px 16px;
        font-size: 9.5pt;
        font-weight: 600;
    }}
    #ToastError {{ background: {DANGER}; color: #FFFFFF; border-radius: 10px; padding: 9px 16px; font-size: 9.5pt; font-weight: 600; }}
    """
