# -*- coding: utf-8 -*-
"""
旧版 Word（.doc，Word 97-2003 二进制格式）纯 Python 文本提取器。

不依赖 Microsoft Word、LibreOffice 或 antiword：直接解析 OLE 复合文档中的
WordDocument 流与 Table 流的分片表（Piece Table），按字符编码还原正文。
对于实际为 docx/RTF/纯文本但扩展名为 .doc 的文件，由导入器另行识别。

作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import io
import re
import struct
from typing import Any


class DocParseError(Exception):
    """旧版 .doc 文件解析失败。"""


def _decode_compressed(raw: bytes) -> str:
    """
    解码分片表中的压缩（单字节）文本分片。

    Word 97 压缩分片使用 ANSI 代码页：纯英文为 CP1252，
    中文环境下可能为 GBK 字节，这里按 ASCII -> GBK -> CP1252 依次尝试。

    @param raw 原始字节
    @return 解码文本
    @author user-lwl
    @date 2026-12-17
    """
    if all(b < 0x80 for b in raw):
        return raw.decode("ascii", errors="replace")
    try:
        return raw.decode("gbk")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _parse_piece_table(word_document: bytes, clx: bytes, ccp_text: int) -> str:
    """
    解析 CLX 中的分片表并拼接正文。

    @param word_document WordDocument 流数据
    @param clx CLX 数据（位于 Table 流 fcClx 处）
    @param ccp_text 主文档字符数（用于截断页眉页脚等附加文本）
    @return 原始正文（含 Word 控制字符）
    @author user-lwl
    @date 2026-12-17
    """
    pos = 0
    pcdt: bytes | None = None
    while pos < len(clx):
        clxt = clx[pos]
        if clxt == 0x01:
            # Prc：跳过格式信息（clxt + cbGrpprl(2) + grpprl）
            if pos + 3 > len(clx):
                break
            cb = struct.unpack_from("<H", clx, pos + 1)[0]
            pos += 3 + cb
        elif clxt == 0x02:
            # Pcdt：clxt + lcb(4) + PlcPcd
            if pos + 5 > len(clx):
                break
            lcb = struct.unpack_from("<I", clx, pos + 1)[0]
            pcdt = clx[pos + 5: pos + 5 + lcb]
            break
        else:
            break
    if not pcdt or len(pcdt) < 16:
        return ""
    # PlcPcd = (n+1) 个 CP（4 字节） + n 个 PCD（8 字节），lcb = 12n + 4
    n = (len(pcdt) - 4) // 12
    if n <= 0 or n > 5_000_000:
        return ""
    try:
        cps = struct.unpack_from(f"<{n + 1}I", pcdt, 0)
    except struct.error:
        return ""
    pcd_offset = 4 * (n + 1)
    pieces: list[str] = []
    for i in range(n):
        cp_start, cp_end = cps[i], cps[i + 1]
        if cp_end <= cp_start:
            continue
        length = cp_end - cp_start
        if length > 20_000_000:
            break
        pcd = pcdt[pcd_offset + 8 * i: pcd_offset + 8 * i + 8]
        if len(pcd) < 8:
            break
        fc_raw = struct.unpack_from("<I", pcd, 2)[0]
        if fc_raw & 0x40000000:
            # 压缩分片：每个字符 1 字节，真实偏移为 (fc & 0x3FFFFFFF) / 2
            fc = (fc_raw & 0x3FFFFFFF) // 2
            raw = word_document[fc: fc + length]
            if not raw:
                continue
            pieces.append(_decode_compressed(raw))
        else:
            # 非压缩分片：UTF-16LE，每个字符 2 字节
            fc = fc_raw & 0x3FFFFFFF
            raw = word_document[fc: fc + length * 2]
            if not raw:
                continue
            pieces.append(raw.decode("utf-16le", errors="replace"))
    text = "".join(pieces)
    if ccp_text and 0 < ccp_text < len(text):
        text = text[:ccp_text]
    return text


def _clean_word_text(raw: str) -> str:
    """
    清理 Word 正文中的控制字符与域代码，并整理为段落文本。

    @param raw 原始正文
    @return 以空行分隔段落的纯文本
    @author user-lwl
    @date 2026-12-17
    """
    if not raw:
        return ""
    # 常见 Word 控制字符替换
    text = raw.replace("\r", "\n")
    text = text.replace("\x0b", " ").replace("\x0c", "\n")
    text = text.replace("\x1e", "-").replace("\x1f", "")
    text = text.replace("\x07", "\n").replace("\x0b", " ")
    text = text.replace("\x01", "").replace("\x02", "").replace("\x05", "")
    text = text.replace("\x08", "").replace("\x00", "").replace("\xa0", " ")

    # 处理域代码：\x13 开始，\x14 分隔指令与结果，\x15 结束；仅保留显示结果
    out: list[str] = []
    field_depth = 0
    in_result = False
    for ch in text:
        if ch == "\x13":
            field_depth += 1
            in_result = False
            continue
        if ch == "\x14" and field_depth > 0:
            in_result = True
            continue
        if ch == "\x15" and field_depth > 0:
            field_depth -= 1
            in_result = False
            continue
        if field_depth > 0 and not in_result:
            continue
        out.append(ch)
    text = "".join(out)

    # 去掉软连字符、零宽字符与私有区符号
    text = re.sub(r"[\u00ad\u200b-\u200f\ue000-\uf8ff]", "", text)
    # 逐行清理：压缩空格与制表符
    paragraphs: list[str] = []
    for line in text.split("\n"):
        line = line.replace("\t", " ")
        line = re.sub(r"[ \f\v]+", " ", line).strip()
        if line:
            paragraphs.append(line)
    # 去掉连续重复的空段
    return "\n\n".join(paragraphs)


def extract_doc_text(data: bytes) -> str:
    """
    从 Word 97-2003 .doc 二进制数据中提取文本。

    @param data .doc 文件完整字节
    @return 以空行分隔段落的纯文本
    @raises DocParseError 当文件不是有效的 Word 文档或解析失败时抛出
    @author user-lwl
    @date 2026-12-17
    """
    if not data:
        raise DocParseError("文件内容为空")
    try:
        import olefile
    except Exception as exc:  # pragma: no cover - 依赖缺失时给出明确提示
        raise DocParseError("缺少 olefile 依赖，无法解析 .doc 文件") from exc

    stream = io.BytesIO(data)
    try:
        if not olefile.isOleFile(stream):
            raise DocParseError("不是有效的 Word 97-2003（.doc）文件")
        stream.seek(0)
        ole = olefile.OleFileIO(stream)
    except DocParseError:
        raise
    except Exception as exc:
        raise DocParseError("无法打开 .doc 复合文档") from exc

    try:
        if not ole.exists("WordDocument"):
            raise DocParseError("该 .doc 文件中未找到正文数据流（可能为其他类型的 OLE 文档）")
        word_doc = ole.openstream("WordDocument").read()
        if len(word_doc) < 0x0200:
            raise DocParseError(".doc 文件正文数据不完整")

        # FibBase.flags 的 bit 9（0x0200）决定使用 0Table 还是 1Table
        flags = struct.unpack_from("<H", word_doc, 0x0A)[0]
        table_name = "1Table" if (flags & 0x0200) else "0Table"
        if not ole.exists(table_name):
            alt = "0Table" if table_name == "1Table" else "1Table"
            if ole.exists(alt):
                table_name = alt
            else:
                raise DocParseError("该 .doc 文件缺少表格流，无法定位正文")

        table_data = ole.openstream(table_name).read()
        # FIB 中 fcClx / lcbClx 固定位于 0x01A2 / 0x01A6（Word 97 及以上）
        if len(word_doc) < 0x01AA:
            raise DocParseError(".doc 文件头不完整")
        fc_clx, lcb_clx = struct.unpack_from("<II", word_doc, 0x01A2)
        if lcb_clx == 0 or fc_clx + lcb_clx > len(table_data):
            raise DocParseError("无法在 .doc 中定位正文分片表")
        clx = table_data[fc_clx: fc_clx + lcb_clx]
        # 主文档字符数 ccpText 位于 FibRgLw97 起始后的第 3 个 4 字节字段（FIB 偏移 0x4C）
        ccp_text = struct.unpack_from("<I", word_doc, 0x004C)[0]
        raw_text = _parse_piece_table(word_doc, clx, ccp_text)
        cleaned = _clean_word_text(raw_text)
        if not cleaned:
            raise DocParseError(".doc 文件正文为空或格式不受支持")
        return cleaned
    finally:
        try:
            ole.close()
        except Exception:
            pass
