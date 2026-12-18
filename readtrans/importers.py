# -*- coding: utf-8 -*-
"""
文章导入解析器。

支持从 txt、markdown、docx、doc（Word 97-2003）与 pdf 中提取英文正文，
统一输出标题与段落列表。所有异常统一包装为 ArticleImportError，
方便界面向用户展示可读的失败原因。

作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import html
import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

from .doc_legacy import DocParseError, extract_doc_text
from .textutil import (
    collapse_spaces,
    join_lines,
    letter_count,
    normalize_newlines,
    split_paragraphs,
)

# 支持的文件扩展名（不含点）
SUPPORTED_EXTENSIONS = ("txt", "text", "md", "markdown", "docx", "doc", "pdf")

# 文件选择对话框过滤器
FILE_DIALOG_FILTER = (
    "支持的文章 (*.txt *.md *.markdown *.docx *.doc *.pdf);;"
    "文本文件 (*.txt *.text);;"
    "Markdown (*.md *.markdown);;"
    "Word 文档 (*.docx *.doc);;"
    "PDF 文档 (*.pdf);;"
    "所有文件 (*.*)"
)

# 单文件大小上限与正文长度上限
MAX_FILE_BYTES = 40 * 1024 * 1024
MAX_TEXT_CHARS = 400_000


class ArticleImportError(Exception):
    """导入文章失败时抛出的用户可读异常。"""


@dataclass
class ParsedDocument:
    """导入解析结果。"""

    title: str
    paragraphs: list[str]
    format: str
    original_filename: str = ""
    warnings: list[str] = field(default_factory=list)

    @property
    def body_text(self) -> str:
        """以空行连接各段落的纯文本正文。"""
        return "\n\n".join(self.paragraphs)

    @property
    def word_count(self) -> int:
        """英文单词数。"""
        return len(re.findall(r"[A-Za-z][A-Za-z'’\-]*", self.body_text))


def make_title_from_filename(filename: str) -> str:
    """
    由文件名生成默认文章标题。

    @param filename 文件名（可含路径）
    @return 清理后的标题
    @author user-lwl
    @date 2026-12-17
    """
    stem = Path(filename).stem
    stem = stem.replace("_", " ").replace("　", " ")
    stem = collapse_spaces(stem)
    return (stem or "未命名文章")[:120]


def _decode_plain_bytes(data: bytes) -> str:
    """
    自动识别编码并解码纯文本字节。

    @param data 文件字节
    @return 解码后的文本
    @raises ArticleImportError 所有候选编码均无法解码时抛出
    @author user-lwl
    @date 2026-12-17
    """
    if not data:
        raise ArticleImportError("文件内容为空")
    # BOM 明确时优先按 BOM 解码
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig", errors="replace")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    for encoding in ("utf-8", "gb18030", "big5"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    # 最后兜底：按 UTF-8 替换无法识别的字节，避免整篇无法导入
    return data.decode("utf-8", errors="replace")


def _looks_like_binary(data: bytes) -> bool:
    """
    粗略判断字节内容是否像二进制文件（含大量 NUL 字节）。

    @param data 文件字节（前若干 KB 即可）
    @return 是否像二进制
    @author user-lwl
    @date 2026-12-17
    """
    sample = data[:4096]
    if not sample:
        return False
    # UTF-16 文本含有均匀分布的 NUL 字节，需排除 BOM 情况
    if sample.startswith((b"\xff\xfe", b"\xfe\xff")):
        return False
    nul_ratio = sample.count(b"\x00") / len(sample)
    return nul_ratio > 0.05


def _text_looks_corrupt(text: str) -> bool:
    """
    粗略判断解码后的文本是否为乱码（含大量替换字符或非空白控制字符）。

    用于拦截随机二进制、压缩数据或损坏编码被误当作纯文本导入的情况。

    @param text 解码并分段后的正文文本
    @return 是否疑似乱码文本
    @author user-lwl
    @date 2026-12-17
    """
    sample = (text or "")[:20000]
    if not sample:
        return False
    suspicious = 0
    for ch in sample:
        if ch == "\ufffd" or (ord(ch) < 32 and ch not in "\t\n\r\f"):
            suspicious += 1
    return suspicious >= 3 and suspicious / len(sample) > 0.05


def markdown_to_paragraphs(text: str) -> list[str]:
    """
    将 Markdown 文本转换为便于阅读的纯文本段落。

    去除标题井号、强调标记、链接地址、图片、代码围栏与表格竖线等，
    保留标题、列表项与正文的段落结构。

    @param text Markdown 原文
    @return 段落列表
    @author user-lwl
    @date 2026-12-17
    """
    text = normalize_newlines(text)
    # 去掉 YAML frontmatter
    text = re.sub(r"\A---\s*\n.*?\n---\s*\n", "", text, flags=re.S)
    # 去掉 HTML 注释
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)

    def inline_clean(value: str) -> str:
        """清理行内 Markdown 标记。"""
        value = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", value)  # 图片保留 alt
        value = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", value)  # 链接保留文字
        value = re.sub(r"\[\^[^\]]+\]", "", value)  # 脚注引用
        value = re.sub(r"`([^`]*)`", r"\1", value)  # 行内代码
        value = re.sub(r"\*\*(.+?)\*\*", r"\1", value)
        value = re.sub(r"__(.+?)__", r"\1", value)
        value = re.sub(r"(?<!\w)\*([^*\n]+)\*(?!\w)", r"\1", value)
        value = re.sub(r"(?<!\w)_([^_\n]+)_(?!\w)", r"\1", value)
        value = re.sub(r"~~(.+?)~~", r"\1", value)
        value = re.sub(r"<br\s*/?>", " ", value, flags=re.I)
        value = re.sub(r"</?[A-Za-z][^>]*>", "", value)
        value = value.replace("\\*", "*").replace("\\_", "_").replace("\\#", "#")
        return html.unescape(value).strip()

    paragraphs: list[str] = []
    buffer: list[str] = []
    in_code = False
    code_fence = ""

    def flush_buffer() -> None:
        """将缓冲区中的连续普通行合并为一个段落。"""
        nonlocal buffer
        if not buffer:
            return
        para = join_lines([inline_clean(line) for line in buffer])
        buffer = []
        if para:
            paragraphs.append(para)

    for raw_line in text.split("\n"):
        line = raw_line.rstrip()
        stripped = line.strip()
        # 围栏代码块：跳过整块内容，避免代码混入文章正文
        fence_match = re.match(r"^(```+|~~~+)", stripped)
        if fence_match:
            if not in_code:
                flush_buffer()
                in_code = True
                code_fence = fence_match.group(1)[:3]
            elif stripped.startswith(code_fence):
                in_code = False
            continue
        if in_code:
            continue
        if not stripped:
            flush_buffer()
            continue
        # 分隔线
        if re.fullmatch(r"([-*_]\s*){3,}", stripped):
            flush_buffer()
            continue
        # ATX 标题
        heading = re.match(r"^#{1,6}\s+(.*?)\s*#*\s*$", stripped)
        if heading:
            flush_buffer()
            title_text = inline_clean(heading.group(1))
            if title_text:
                paragraphs.append(title_text)
            continue
        # Setext 标题下划线：忽略整行 === / ---
        if re.fullmatch(r"=+|-+", stripped) and buffer:
            flush_buffer()
            continue
        # 引用块
        if stripped.startswith(">"):
            content = inline_clean(re.sub(r"^>\s?", "", stripped))
            if content:
                buffer.append(content)
            continue
        # 无序列表
        bullet = re.match(r"^[-*+]\s+(.*)$", stripped)
        if bullet:
            flush_buffer()
            content = inline_clean(bullet.group(1))
            if content:
                paragraphs.append("• " + content)
            continue
        # 有序列表（保留序号）
        ordered = re.match(r"^(\d+)[.)]\s+(.*)$", stripped)
        if ordered:
            flush_buffer()
            content = inline_clean(ordered.group(2))
            if content:
                paragraphs.append(f"{ordered.group(1)}. {content}")
            continue
        # 表格行转换为以竖线分隔的普通文本
        if stripped.startswith("|") and stripped.endswith("|"):
            cells = [inline_clean(c) for c in stripped.strip("|").split("|")]
            cells = [c for c in cells if c and not re.fullmatch(r":?-{2,}:?", c)]
            if cells:
                buffer.append("  ".join(cells))
            continue
        buffer.append(stripped)
    flush_buffer()
    return paragraphs


def _paragraph_text_from_xml(p_element) -> str:
    """
    从 WordprocessingML 段落元素中按顺序提取全部文本（含超链接）。

    @param p_element w:p 元素
    @return 段落文本
    @author user-lwl
    @date 2026-12-17
    """
    from docx.oxml.ns import qn

    parts: list[str] = []
    for node in p_element.iter():
        tag = node.tag
        if tag == qn("w:t"):
            parts.append(node.text or "")
        elif tag == qn("w:tab"):
            parts.append(" ")
        elif tag in (qn("w:br"), qn("w:cr")):
            parts.append(" ")
    return "".join(parts)


def extract_docx_paragraphs(source: str | Path | BinaryIO) -> list[str]:
    """
    按文档顺序提取 .docx 中的段落与表格文本。

    @param source 文件路径或二进制文件对象
    @return 段落列表
    @raises ArticleImportError 文档损坏或不是有效 docx 时抛出
    @author user-lwl
    @date 2026-12-17
    """
    try:
        import docx
        from docx.oxml.ns import qn
        from docx.table import Table
    except Exception as exc:  # pragma: no cover
        raise ArticleImportError("缺少 python-docx 依赖，无法解析 .docx 文件") from exc

    try:
        if isinstance(source, (str, Path)):
            document = docx.Document(str(source))
        else:
            source.seek(0)
            document = docx.Document(source)
    except Exception as exc:
        raise ArticleImportError("无法读取 .docx 文件（文件可能已损坏、加密或并非 Word 文档）") from exc

    paragraphs: list[str] = []
    try:
        body = document.element.body
        for child in body.iterchildren():
            if child.tag == qn("w:p"):
                text = collapse_spaces(_paragraph_text_from_xml(child))
                if text:
                    paragraphs.append(text)
            elif child.tag == qn("w:tbl"):
                table = Table(child, document)
                for row in table.rows:
                    cells: list[str] = []
                    for cell in row.cells:
                        cell_text = collapse_spaces(" ".join(p.text for p in cell.paragraphs))
                        if cell_text and (not cells or cells[-1] != cell_text):
                            cells.append(cell_text)
                    if cells:
                        paragraphs.append("  ".join(cells))
            elif child.tag == qn("w:sdt"):
                # 内容控件：递归提取其中的段落
                for p in child.iter(qn("w:p")):
                    text = collapse_spaces(_paragraph_text_from_xml(p))
                    if text:
                        paragraphs.append(text)
    except Exception as exc:
        raise ArticleImportError("解析 .docx 正文时出错，文档结构可能异常") from exc
    return paragraphs


def _strip_rtf(text: str) -> str:
    """
    粗略提取 RTF 文本（用于扩展名为 .doc 但实际为 RTF 的文件）。

    @param text RTF 文本
    @return 纯文本
    @author user-lwl
    @date 2026-12-17
    """
    # 去掉字体表、样式表、颜色表等控制组
    out = re.sub(r"\{\\\*?\\(?:fonttbl|colortbl|stylesheet|info|pict)[^{}]*(?:\{[^{}]*\}[^{}]*)*\}", "", text)
    out = re.sub(r"\\'([0-9a-fA-F]{2})", lambda m: bytes([int(m.group(1), 16)]).decode("cp1252", errors="replace"), out)
    out = out.replace("\\par", "\n").replace("\\line", "\n").replace("\\tab", " ")
    out = re.sub(r"\\[a-zA-Z]+-?\d* ?", "", out)
    out = out.replace("{", "").replace("}", "")
    # 去除 \uN 形式的 Unicode 转义残留
    return out


def _extract_pdf_with_pypdf(data: bytes) -> list[str]:
    """
    使用 pypdf（BSD-3-Clause）从内存字节作为 PDF 文本提取方案。

    从字节流打开可避免损坏 PDF 的异常链持有文件句柄，
    防止导入失败后原文件在 Windows 上被锁定无法重命名或删除。

    @param data PDF 文件字节
    @return 段落列表
    @raises ArticleImportError 解析失败时抛出
    @author user-lwl
    @date 2026-12-17
    """
    try:
        from pypdf import PdfReader
    except Exception as exc:
        raise ImportError("pypdf-missing") from exc
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:
        raise ArticleImportError("无法打开 PDF 文件（文件可能已损坏或不是 PDF 格式）") from exc
    if getattr(reader, "is_encrypted", False):
        try:
            if reader.decrypt("") == 0:
                raise ArticleImportError("PDF 文件已加密，需要密码才能打开")
        except ArticleImportError:
            raise
        except Exception as exc:
            raise ArticleImportError("PDF 文件已加密，需要密码才能打开") from exc
    paragraphs: list[str] = []
    for page in reader.pages:
        try:
            raw_text = page.extract_text() or ""
        except Exception:
            continue
        for block in re.split(r"\n\s*\n", raw_text):
            lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
            lines = [ln for ln in lines if not re.fullmatch(r"[-—–\s]*\d{1,3}[-—–\s]*", ln)]
            para = join_lines(lines)
            if para and re.search(r"[A-Za-z]{2,}", para):
                paragraphs.append(para)
    if not paragraphs or sum(letter_count(p) for p in paragraphs) < 20:
        raise ArticleImportError("该 PDF 未提取到有效英文文本（可能是扫描件或图片型 PDF，请先 OCR 或导入 TXT/DOCX）")
    return paragraphs


def extract_pdf_paragraphs(path: Path, raw_bytes: bytes | None = None) -> list[str]:
    """
    提取 PDF 正文，使用 pypdf（BSD-3-Clause）从内存字节流读取。

    不依赖 AGPL 许可的 PyMuPDF；内存流读取不持有原文件句柄。

    @param path PDF 文件路径
    @param raw_bytes 可选的文件字节（parse_file 已读取时可传入，避免重复读盘）
    @return 段落列表
    @raises ArticleImportError 无法读取或提取文本时抛出
    @author user-lwl
    @date 2026-12-17
    """
    data = raw_bytes
    if data is None:
        try:
            data = Path(path).read_bytes()
        except OSError as exc:
            raise ArticleImportError(f"无法读取 PDF 文件：{exc}") from exc
    if not data:
        raise ArticleImportError("文件内容为空")
    try:
        return _extract_pdf_with_pypdf(data)
    except ArticleImportError:
        raise
    except Exception as exc:
        raise ArticleImportError("无法解析 PDF 文件（文件可能已损坏、加密或为扫描件）") from exc


def parse_file(path: str | Path, display_name: str | None = None) -> ParsedDocument:
    """
    解析单个文章文件。

    @param path 文件路径
    @param display_name 可选展示文件名（用于错误信息与标题）
    @return ParsedDocument 解析结果
    @raises ArticleImportError 文件不存在、格式不支持、解析失败或内容为空时抛出
    @author user-lwl
    @date 2026-12-17
    """
    file_path = Path(path)
    name = display_name or file_path.name
    ext = file_path.suffix.lower().lstrip(".")
    if ext not in SUPPORTED_EXTENSIONS:
        raise ArticleImportError(f"暂不支持的文件格式：.{ext or '未知'}（支持 txt、md、docx、doc、pdf）")
    if not file_path.exists():
        raise ArticleImportError("文件不存在或已被移动")
    if not file_path.is_file():
        raise ArticleImportError("所选路径不是文件")
    try:
        size = file_path.stat().st_size
    except OSError as exc:
        raise ArticleImportError(f"无法读取文件信息：{exc}") from exc
    if size == 0:
        raise ArticleImportError("文件内容为空")
    if size > MAX_FILE_BYTES:
        raise ArticleImportError(f"文件过大（超过 {MAX_FILE_BYTES // 1024 // 1024} MB），请拆分后再导入")

    try:
        raw_bytes = file_path.read_bytes()
    except OSError as exc:
        raise ArticleImportError(f"无法读取文件：{exc}") from exc

    paragraphs: list[str] = []
    fmt = ext
    try:
        if ext in ("txt", "text"):
            if _looks_like_binary(raw_bytes):
                raise ArticleImportError("文件内容不是纯文本，可能为二进制格式或已损坏")
            text = _decode_plain_bytes(raw_bytes)
            paragraphs = split_paragraphs(text)
        elif ext in ("md", "markdown"):
            if _looks_like_binary(raw_bytes):
                raise ArticleImportError("文件内容不是纯文本，可能为二进制格式或已损坏")
            text = _decode_plain_bytes(raw_bytes)
            paragraphs = markdown_to_paragraphs(text)
        elif ext == "docx":
            paragraphs = extract_docx_paragraphs(file_path)
        elif ext == "doc":
            paragraphs, fmt = _parse_doc_any(raw_bytes)
        elif ext == "pdf":
            paragraphs = extract_pdf_paragraphs(file_path, raw_bytes)
        else:  # pragma: no cover - 前面已校验
            raise ArticleImportError(f"暂不支持的文件格式：.{ext}")
    except ArticleImportError:
        raise
    except DocParseError as exc:
        raise ArticleImportError(str(exc)) from exc
    except Exception as exc:
        raise ArticleImportError(f"解析文件时出错：{exc}") from exc

    paragraphs = [p.strip() for p in paragraphs if p and p.strip()]
    body = "\n\n".join(paragraphs)
    if _text_looks_corrupt(body):
        raise ArticleImportError("文件内容疑似乱码或二进制数据，无法作为文本文章导入，请确认文件编码后重试")
    if not paragraphs or letter_count(body) < 20:
        raise ArticleImportError("未从文件中提取到有效的英文正文，请检查文件内容")
    if len(body) > MAX_TEXT_CHARS:
        raise ArticleImportError(f"文章内容过长（超过 {MAX_TEXT_CHARS // 10000} 万字符），请拆分后再导入")

    return ParsedDocument(
        title=make_title_from_filename(name),
        paragraphs=paragraphs,
        format=fmt,
        original_filename=name,
    )


def _parse_doc_any(raw_bytes: bytes) -> tuple[list[str], str]:
    """
    解析扩展名为 .doc 的文件，并识别实际格式（OLE/RTF/HTML/DOCX/纯文本）。

    @param raw_bytes 文件字节
    @return (段落列表, 实际格式)
    @raises ArticleImportError 解析失败时抛出
    @author user-lwl
    @date 2026-12-17
    """
    head = raw_bytes[:8]
    # 实际为 docx（部分系统改扩展名）
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
                if "word/document.xml" in zf.namelist():
                    return extract_docx_paragraphs(io.BytesIO(raw_bytes)), "docx"
        except Exception:
            pass
    stripped = raw_bytes.lstrip()
    # 实际为 RTF
    if stripped.startswith(b"{\\rtf"):
        text = _strip_rtf(stripped.decode("latin-1", errors="replace"))
        paras = split_paragraphs(text)
        return paras, "rtf"
    # 实际为 HTML（Word 另存为网页）
    if re.match(rb"<(!doctype|html|head|body|meta)", stripped[:200], flags=re.I):
        text = stripped.decode("utf-8", errors="replace")
        text = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", text, flags=re.S | re.I)
        text = re.sub(r"</(p|div|h\d|li|tr)>", "\n\n", text, flags=re.I)
        text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
        text = re.sub(r"<[^>]+>", "", text)
        paras = split_paragraphs(html.unescape(text))
        return paras, "html"
    # 标准 Word 97-2003 复合文档
    if head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return split_paragraphs(extract_doc_text(raw_bytes)), "doc"
    # 可能是纯文本误标为 .doc
    if not _looks_like_binary(raw_bytes):
        return split_paragraphs(_decode_plain_bytes(raw_bytes)), "txt"
    raise ArticleImportError("不是有效的 Word .doc 文件（若为新版文档请另存为 .docx 后导入）")
