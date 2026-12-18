# -*- coding: utf-8 -*-
"""
文本处理工具。

提供段落切分、划词类型判断、文本规范化、长文本分块与 HTML 转义等纯函数，
供导入器、词典、翻译服务与界面共同使用。
作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import hashlib
import html
import re

# 英文单词（允许内部撇号与连字符）
WORD_RE = re.compile(r"[A-Za-z][A-Za-z'’\-]*")
# 用于匹配单个待查词（首尾不包含标点）
SINGLE_WORD_RE = re.compile(r"^[A-Za-z][A-Za-z'’\-]*$")
# 句末标点后分句
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。！？])(?:[\"'”’)\]]*)\s+")


def normalize_newlines(text: str) -> str:
    """
    统一换行符并移除零宽字符与 BOM。

    @param text 原始文本
    @return 规范化换行后的文本
    @author user-lwl
    @date 2026-12-17
    """
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\ufeff", "").replace("\u200b", "").replace("\xa0", " ")
    # 部分资料使用私有区字符代替撇号
    text = re.sub(r"[\ue000-\uf8ff]", "’", text)
    return text


def normalize_apostrophes(text: str) -> str:
    """
    将弯撇号统一为直撇号，便于词典查询与匹配。

    @param text 输入文本
    @return 统一撇号后的文本
    @author user-lwl
    @date 2026-12-17
    """
    return (text or "").replace("’", "'").replace("‘", "'").replace("`", "'")


def collapse_spaces(text: str) -> str:
    """
    将连续空白压缩为单个空格并去除首尾空白。

    @param text 输入文本
    @return 压缩后的文本
    @author user-lwl
    @date 2026-12-17
    """
    return re.sub(r"\s+", " ", text or "").strip()


def normalize_for_match(text: str) -> str:
    """
    生成用于句子匹配的规范化文本（小写、统一引号、压缩空白）。

    仅用于比较，不用于展示。

    @param text 输入文本
    @return 规范化文本
    @author user-lwl
    @date 2026-12-17
    """
    text = (text or "").replace("’", "'").replace("‘", "'")
    text = text.replace("“", '"').replace("”", '"').replace("–", "-").replace("—", "-")
    text = re.sub(r"\s+", " ", text)
    # 去除首尾引号、空白与常见尾随标点外的空白
    return text.strip().lower()


def make_cache_key(text: str) -> str:
    """
    计算缓存键（按空白归一化后的原文 SHA1 前 32 位）。

    @param text 原文文本
    @return 32 位十六进制缓存键
    @author user-lwl
    @date 2026-12-17
    """
    normalized = re.sub(r"\s+", " ", normalize_newlines(text)).strip()
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:32]


def word_count(text: str) -> int:
    """
    统计英文单词数量。

    @param text 文本
    @return 单词数量
    @author user-lwl
    @date 2026-12-17
    """
    return len(WORD_RE.findall(text or ""))


def letter_count(text: str) -> int:
    """
    统计英文字母数量。

    @param text 文本
    @return 字母数量
    @author user-lwl
    @date 2026-12-17
    """
    return len(re.findall(r"[A-Za-z]", text or ""))


def join_lines(lines: list[str]) -> str:
    """
    合并同一段落内的多行文本，处理行尾连字符断词。

    @param lines 行列表
    @return 合并后的段落文本
    @author user-lwl
    @date 2026-12-17
    """
    result = ""
    for raw in lines:
        line = (raw or "").strip()
        if not line:
            continue
        if not result:
            result = line
            continue
        if result.endswith("-") and len(result) >= 2 and result[-2].isalpha() and line[:1].islower():
            # 行尾连字符断词：直接拼接并去掉连字符
            result = result[:-1] + line
        else:
            result += " " + line
    return collapse_spaces(result)


def split_paragraphs(text: str) -> list[str]:
    """
    将纯文本切分为段落列表。

    优先按空行分段；若全文没有空行，则按单个换行分段。

    @param text 原始文本
    @return 段落列表（已清理空白、去除空段）
    @author user-lwl
    @date 2026-12-17
    """
    text = normalize_newlines(text)
    if not text.strip():
        return []
    blocks = re.split(r"\n[ \t]*\n+", text.strip())
    if len(blocks) == 1 and "\n" in blocks[0]:
        blocks = [line for line in blocks[0].split("\n") if line.strip()]
    paragraphs: list[str] = []
    for block in blocks:
        lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
        if not lines:
            continue
        para = join_lines(lines)
        if para:
            paragraphs.append(para)
    return paragraphs


def paragraphs_to_text(paragraphs: list[str]) -> str:
    """
    将段落列表还原为以空行分隔的纯文本，用于编辑框展示。

    @param paragraphs 段落列表
    @return 纯文本
    @author user-lwl
    @date 2026-12-17
    """
    return "\n\n".join(p.strip() for p in paragraphs if p and p.strip())


def clean_selection(raw: str) -> str:
    """
    清理 QTextEdit 选区文本。

    Qt 使用 U+2029 表示段落分隔，这里还原为换行并去除首尾空白。

    @param raw 选区原始文本
    @return 清理后的文本
    @author user-lwl
    @date 2026-12-17
    """
    if not raw:
        return ""
    text = raw.replace("\u2029", "\n").replace("\u2028", "\n")
    text = text.replace("\xa0", " ")
    return text.strip()


def classify_selection(raw: str) -> tuple[str, str]:
    """
    判断选区类型。

    返回 (kind, cleaned)：
    - empty：无有效英文内容；
    - word：单个英文单词，用于查词典；
    - phrase：短语（不含句末标点且不超过 6 个词），用于短句翻译；
    - sentence：句子或段落，用于句段翻译。

    @param raw 选区原始文本
    @return (类型, 清理后的文本)
    @author user-lwl
    @date 2026-12-17
    """
    text = clean_selection(raw)
    text = re.sub(r"\s+", " ", text)
    if not text or not re.search(r"[A-Za-z]", text):
        return "empty", ""
    stripped = text.strip().strip("\"'“”‘’()[]{}")
    # 去掉尾部句读后判断单词
    word_candidate = stripped.rstrip(".,;:!?，。；：！？")
    if SINGLE_WORD_RE.fullmatch(word_candidate) and len(word_candidate) <= 40:
        return "word", word_candidate
    words = WORD_RE.findall(text)
    has_sentence_end = bool(re.search(r"[.!?。！？]\s*$", text))
    if len(words) <= 6 and not has_sentence_end and "\n" not in text:
        return "phrase", text
    return "sentence", text


def split_chunks(text: str, limit: int = 1600) -> list[str]:
    """
    将长文本切分为不超过 limit 字符的块，优先在句子边界切分。

    @param text 原文文本
    @param limit 单块最大字符数
    @return 文本块列表
    @author user-lwl
    @date 2026-12-17
    """
    text = collapse_spaces(text)
    if not text:
        return []
    if len(text) <= limit:
        return [text]

    # 先按句子边界切分
    sentences = [s.strip() for s in SENTENCE_SPLIT_RE.split(text) if s.strip()]
    units: list[str] = []
    for sent in sentences:
        if len(sent) <= limit:
            units.append(sent)
            continue
        # 单句过长时按分号/逗号/空格继续切分
        parts = re.split(r"(?<=[;:，；、,])\s+|\s+(?=\S)", sent)
        buffer = ""
        for part in parts:
            part = part.strip()
            if not part:
                continue
            if len(part) > limit:
                if buffer:
                    units.append(buffer)
                    buffer = ""
                for i in range(0, len(part), limit):
                    units.append(part[i:i + limit])
                continue
            if buffer and len(buffer) + 1 + len(part) > limit:
                units.append(buffer)
                buffer = part
            else:
                buffer = (buffer + " " + part).strip()
        if buffer:
            units.append(buffer)

    # 合并短句为接近 limit 的块
    chunks: list[str] = []
    buffer = ""
    for unit in units:
        if not buffer:
            buffer = unit
        elif len(buffer) + 1 + len(unit) <= limit:
            buffer += " " + unit
        else:
            chunks.append(buffer)
            buffer = unit
    if buffer:
        chunks.append(buffer)
    return chunks


def escape_html(text: str) -> str:
    """
    转义文本中的 HTML 特殊字符，保留换行。

    @param text 原始文本
    @return 可安全嵌入 HTML 的文本
    @author user-lwl
    @date 2026-12-17
    """
    escaped = html.escape(text or "", quote=False)
    return escaped.replace("\n", "<br/>")


def short_text(text: str, limit: int = 48) -> str:
    """
    截断过长文本用于列表展示。

    @param text 原始文本
    @param limit 最大字符数
    @return 截断后的文本（超出时追加省略号）
    @author user-lwl
    @date 2026-12-17
    """
    text = collapse_spaces(text)
    if len(text) <= limit:
        return text
    return text[: max(1, limit - 1)].rstrip() + "…"
