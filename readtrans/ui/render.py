# -*- coding: utf-8 -*-
"""
富文本渲染工具。

将文章、全文译文与词典释义渲染为 Qt 富文本支持的 HTML（以内联样式为主），
并提供段落行距与段间距的后处理函数，确保长文阅读舒适。
作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import html as _html

from PyQt5.QtGui import QTextBlockFormat, QTextCursor, QTextDocument

from ..dictionary import DictionaryResult
from ..models import Article
from . import theme


def _esc(text: str) -> str:
    """转义 HTML 特殊字符。"""
    return _html.escape(text or "", quote=False)


def render_article_html(article: Article, font_px: int) -> str:
    """
    渲染中间阅读区的文章正文 HTML。

    @param article 文章对象
    @param font_px 正文字号（逻辑像素）
    @return HTML 字符串
    @author user-lwl
    @date 2026-12-17
    """
    body_color = "#26312F"
    paragraphs = []
    for para in article.paragraphs:
        paragraphs.append(f'<p style="margin:0 0 18px 0; color:{body_color};">{_esc(para.en)}</p>')
    body_font = f"'{theme.ARTICLE_FONT}','{theme.ARTICLE_FONT_FALLBACK}','Times New Roman',serif"
    return (
        "<html><body style=\"margin:0; padding:0;\">"
        f'<div style="font-family:{body_font}; font-size:{int(font_px)}px; color:{body_color};">'
        + "".join(paragraphs)
        + "</div></body></html>"
    )


def apply_article_typography(document: QTextDocument, font_px: int, line_percent: int = 185, bottom_margin: float | None = None) -> None:
    """
    为文章文档的每个段落设置行距与段后距。

    @param document 文本文档
    @param font_px 正文字号（用于计算默认段后距）
    @param line_percent 行距百分比（185 表示 1.85 倍）
    @param bottom_margin 段后距（像素），默认按字号自动计算
    @author user-lwl
    @date 2026-12-17
    """
    margin = float(bottom_margin) if bottom_margin is not None else round(font_px * 0.92, 1)
    cursor = QTextCursor(document)
    block = document.begin()
    index = 0
    while block.isValid():
        cursor.setPosition(block.position())
        fmt = QTextBlockFormat()
        fmt.setLineHeight(float(line_percent), QTextBlockFormat.ProportionalHeight)
        fmt.setTopMargin(0.0)
        fmt.setBottomMargin(0.0 if not block.next().isValid() else margin)
        cursor.mergeBlockFormat(fmt)
        block = block.next()
        index += 1


def render_full_translation_html(
    article: Article,
    translations: list[str | None],
    font_px: int,
    title_zh: str | None = None,
    title_pending_text: str = "待翻译…",
) -> str:
    """
    渲染全文译文页 HTML（仅展示中文：标题译文 + 逐段中文译文）。

    英文原文已在中间阅读区展示，全文译文页不再重复显示英文；
    每个段落对应一个独立的文本块，便于点击译文段落时定位并高亮正文原段。

    @param article 文章对象
    @param translations 与段落一一对应的中文译文（缺失为 None）
    @param font_px 文章字号（逻辑像素），用于换算译文字号
    @param title_zh 标题中文译文；None 表示尚未翻译（显示占位文字），空字符串表示标题无需翻译
    @param title_pending_text 标题尚未翻译时显示的占位文字
    @return HTML 字符串
    @author user-lwl
    @date 2026-12-17
    """
    trans_px = max(15, int(font_px) - 1)
    zh_font = f"'{theme.UI_FONT}','Segoe UI','Microsoft YaHei',sans-serif"
    blocks: list[str] = []
    title_text = article.display_title()
    if title_zh is None:
        title_content = title_pending_text
        title_style = (
            f"margin:0; font-family:{zh_font}; font-size:{max(13, trans_px - 3)}px; "
            f"color:{theme.TEXT_MUTED}; font-style:italic; line-height:160%;"
        )
    else:
        title_content = title_zh if title_zh.strip() else title_text
        title_style = (
            f"margin:0; font-family:{zh_font}; font-size:{max(16, trans_px + 1)}px; "
            f"font-weight:700; color:{theme.TEXT}; line-height:160%;"
        )
    blocks.append(
        '<div style="margin:0 0 18px 0; padding:0 0 12px 0; border-bottom:1px solid #E3E8E6;">'
        f'<p style="{title_style}">{_esc(title_content).replace(chr(10), "<br/>")}</p>'
        "</div>"
    )
    for idx in range(len(article.paragraphs)):
        zh = translations[idx] if idx < len(translations) else None
        if zh:
            zh_html = (
                f'<p style="margin:0 0 18px 0; font-family:{zh_font}; font-size:{trans_px}px; '
                f'color:{theme.TEXT}; line-height:175%;">{_esc(zh).replace(chr(10), "<br/>")}</p>'
            )
        else:
            zh_html = (
                f'<p style="margin:0 0 18px 0; font-family:{zh_font}; font-size:{max(13, trans_px - 3)}px; '
                f'color:{theme.TEXT_MUTED}; font-style:italic;">待翻译…</p>'
            )
        blocks.append(zh_html)
    return (
        "<html><body style=\"margin:0; padding:0;\">"
        '<div style="margin:0;">' + "".join(blocks) + "</div>"
        "</body></html>"
    )


def apply_full_translation_typography(document: QTextDocument, src_px: int, dst_px: int) -> None:
    """
    为全文译文文档设置行距（段落间距由外层 div 提供）。

    @param document 文本文档
    @param src_px 英文原文字号
    @param dst_px 中文译文字号
    @author user-lwl
    @date 2026-12-17
    """
    cursor = QTextCursor(document)
    block = document.begin()
    prev_text = ""
    while block.isValid():
        text = block.text()
        fmt = QTextBlockFormat()
        if not text:
            fmt.setLineHeight(60.0, QTextBlockFormat.ProportionalHeight)
            fmt.setTopMargin(0.0)
            fmt.setBottomMargin(0.0)
        elif block.blockNumber() >= 0 and _looks_like_chinese_block(text, prev_text, src_px):
            fmt.setLineHeight(172.0, QTextBlockFormat.ProportionalHeight)
            fmt.setBottomMargin(18.0)
        else:
            fmt.setLineHeight(156.0, QTextBlockFormat.ProportionalHeight)
            fmt.setBottomMargin(7.0)
        cursor.setPosition(block.position())
        cursor.mergeBlockFormat(fmt)
        prev_text = text
        block = block.next()


def _looks_like_chinese_block(text: str, prev_text: str, src_px: int) -> bool:
    """
    粗略判断段落是否为中文译文（含中文字符或“待翻译”占位）。

    @param text 当前块文本
    @param prev_text 上一块文本
    @param src_px 英文字号
    @return 是否为译文块
    @author user-lwl
    @date 2026-12-17
    """
    if any("\u4e00" <= ch <= "\u9fff" for ch in text):
        return True
    if text.startswith("待翻译"):
        return True
    # 英文原文块以拉丁字母开头且较长，不是译文
    return False


def render_dictionary_html(result: DictionaryResult) -> str:
    """
    渲染词典释义 HTML（用于 QLabel 富文本展示）。

    @param result 词典查询结果
    @return HTML 字符串
    @author user-lwl
    @date 2026-12-17
    """
    rows: list[str] = []
    for pos, content in result.senses():
        content_html = _esc(content).replace("\n", "<br/>")
        badge_color = theme.GOLD if pos and not pos.startswith("[") else theme.TEXT_MUTED
        label = f'<span style="color:{badge_color}; font-weight:700;">{_esc(pos)}</span>&nbsp; ' if pos else ""
        rows.append(
            f'<p style="margin:0 0 7px 0; font-size:10.5pt; color:{theme.TEXT};">{label}{content_html}</p>'
        )
    if not rows:
        rows.append(f'<p style="margin:0; color:{theme.TEXT_SECONDARY};">暂无释义</p>')
    # 英文释义（若有）作为附加折叠文本，默认不展示，减少视觉干扰
    return (
        "<html><body style=\"margin:0; padding:0;\">"
        '<div style="line-height:150%;">' + "".join(rows) + "</div>"
        "</body></html>"
    )


def render_vocab_meaning_html(translation: str) -> str:
    """
    将生词本中的释义文本清理为单行纯文本。

    @param translation 释义文本
    @return 清理后的纯文本
    @author user-lwl
    @date 2026-12-17
    """
    lines = [ln.strip() for ln in (translation or "").splitlines() if ln.strip()]
    return "  ".join(lines[:2])
