# -*- coding: utf-8 -*-
"""
构建内置真题文章库。

将多份公开学习资料中的考研英语真题文本整理为统一的 JSON 数据文件，
供 ReadTrans 桌面端只读加载。输出文件：resources/builtin_articles.json。

数据覆盖：
1. 2000-2009 年：考研英语（2010 年前，英语一、二通用）阅读理解 Part A / Part B；
2. 2010-2026 年：考研英语（一）阅读理解 Part A / Part B；
3. 2010-2026 年：考研英语（二）阅读理解 Part A / Part B。

作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import html
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

# 项目根目录与源数据目录
ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / ".cache" / "src"
OUT_FILE = ROOT / "resources" / "builtin_articles.json"

# 数据来源说明，写入产物并展示在“关于”对话框中
SOURCE_NOTES = [
    {
        "name": "kaoyan-english（英语一 2010-2026 精读数据）",
        "url": "https://github.com/xiangjiawei1234-prog/kaoyan-english",
        "usage": "英语（一）2010-2026 阅读理解 Part A / Part B 原文与参考译文",
    },
    {
        "name": "ZY_English（英语二 2010-2026 全量真题数据）",
        "url": "https://github.com/zhaoyang51/ZY_English",
        "usage": "英语（二）2010-2026 阅读理解 Part A / Part B 原文与参考译文",
    },
    {
        "name": "language-learner-texts（历年考研英语一阅读文本）",
        "url": "https://github.com/mentu007/language-learner-texts",
        "usage": "2000-2009 年阅读理解原文",
    },
]


def clean_inline(text: str) -> str:
    """
    清理行内文本中的特殊字符与多余空白。

    @param text 原始文本
    @return 规范化后的文本
    @author user-lwl
    @date 2026-12-17
    """
    if not text:
        return ""
    # 私有区字符在部分资料中代替撇号（如 worlds）
    text = re.sub(r"[\ue000-\uf8ff]", "’", text)
    text = text.replace("\xa0", " ").replace("\u200b", "").replace("\ufeff", "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # 修正原始资料中个别专名后缺少空格的粘连问题
    text = text.replace("Boasdeveloped", "Boas developed").replace("Durkheimdeveloped", "Durkheim developed")
    # 统一空白字符
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    return text.strip()


def strip_latex_or_markdown_inline(text: str) -> str:
    """
    去除行内 Markdown 强调与简单 LaTeX 命令，保留正文文本。

    @param text 原始段落文本
    @return 清理后的纯文本
    @author user-lwl
    @date 2026-12-17
    """
    text = clean_inline(text)
    # 去掉形如 **Passage 1** 的标题行遗留标记
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    # 去掉 _italic_ 形式的下划线强调（避免误伤 snake_case）
    text = re.sub(r"(?<!\w)_([^_\n]+)_(?!\w)", r"\1", text)
    # 转义字符还原
    text = text.replace("\\%", "%").replace("\\&", "&").replace("\\_", "_").replace("\\#", "#")
    return text.strip()


def count_words(text: str) -> int:
    """
    统计英文单词数量。

    @param text 文本
    @return 单词数量
    @author user-lwl
    @date 2026-12-17
    """
    return len(re.findall(r"[A-Za-z][A-Za-z'’\-]*", text))


def join_sentence_translations(items: list[str]) -> str | None:
    """
    将逐句中文译文拼接为段落译文。

    @param items 句子译文列表
    @return 拼接后的段落译文，全部为空时返回 None
    @author user-lwl
    @date 2026-12-17
    """
    parts = [p.strip() for p in items if p and p.strip() and not re.fullmatch(r"\[?\d+\]?", p.strip())]
    if not parts:
        return None
    result = ""
    for part in parts:
        result += part
    return result.strip() or None


def html_fragment_to_text(fragment: str) -> str:
    """
    将英语一精读数据中的句内 HTML 片段转为纯文本。

    新题型中的空格以 button.gap 表示，这里转换为“(41) ______”形式，
    保证打印和阅读时语义清晰。

    @param fragment 含 span/button 标签的 HTML 片段
    @return 纯文本句子
    @author user-lwl
    @date 2026-12-17
    """
    if not fragment:
        return ""
    # 填空按钮转为可读的题号与横线
    text = re.sub(
        r'<button[^>]*class="[^"]*gap[^"]*"[^>]*>\s*(\d+)\s*</button>',
        r" (\1) ______ ",
        fragment,
        flags=re.I,
    )
    text = re.sub(r"<br\s*/?>", " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = clean_inline(text)
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    return text


def is_placeholder_paragraph(text: str) -> bool:
    """
    判断段落是否仅为新题型的填空占位符。

    @param text 段落文本
    @return 是否为占位段落
    @author user-lwl
    @date 2026-12-17
    """
    stripped = re.sub(r"\(\d+\)\s*_+|_+|\[\d+\]|\s+", "", text or "")
    return not re.search(r"[A-Za-z]{2,}", stripped)


def make_article(
    *,
    article_id: str,
    year: int,
    exam: str,
    exam_key: str,
    section: str,
    section_key: str,
    label: str,
    title: str,
    title_is_custom: bool,
    paragraphs: list[dict[str, Any]],
    sentences: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    构造统一结构的文章对象并做基础校验。

    @param article_id 文章唯一标识
    @param year 年份
    @param exam 考试名称（如“英语（一）”）
    @param exam_key 考试分组键（en1/en2/old）
    @param section 试卷板块名称
    @param section_key 板块分组键（partA/partB）
    @param label 篇目标签（Text 1 / 新题型）
    @param title 展示标题
    @param title_is_custom 标题是否为原文标题
    @param paragraphs 段落列表，每项含 en 与可选 zh
    @param sentences 句子列表，每项含 text、zh、pid
    @return 文章字典
    @author user-lwl
    @date 2026-12-17
    """
    clean_paras: list[dict[str, Any]] = []
    for para in paragraphs:
        en = clean_inline(para.get("en") or "")
        if not en or not re.search(r"[A-Za-z]{2,}", en):
            continue
        zh = para.get("zh")
        if isinstance(zh, str):
            zh = clean_inline(zh) or None
        else:
            zh = None
        clean_paras.append({"en": en, "zh": zh})
    if not clean_paras:
        raise ValueError(f"文章 {article_id} 没有有效段落")

    clean_sentences: list[dict[str, Any]] = []
    for sent in sentences or []:
        text = clean_inline(sent.get("text") or "")
        if not text or not re.search(r"[A-Za-z]", text):
            continue
        zh = sent.get("zh")
        zh = clean_inline(zh) if isinstance(zh, str) else None
        if zh and re.fullmatch(r"\[?\d+\]?", zh):
            zh = None
        clean_sentences.append({"text": text, "zh": zh, "pid": int(sent.get("pid") or 0)})

    word_count = sum(count_words(p["en"]) for p in clean_paras)
    if word_count < 40:
        raise ValueError(f"文章 {article_id} 单词数过少：{word_count}")

    has_ref = all(p.get("zh") for p in clean_paras)
    return {
        "id": article_id,
        "source": "builtin",
        "year": int(year),
        "exam": exam,
        "exam_key": exam_key,
        "section": section,
        "section_key": section_key,
        "label": label,
        "title": title.strip(),
        "title_is_custom": bool(title_is_custom),
        "paragraphs": clean_paras,
        "sentences": clean_sentences,
        "word_count": word_count,
        "has_reference_translation": bool(has_ref),
    }


def load_en1_modern() -> list[dict[str, Any]]:
    """
    解析英语（一）2010-2026 精读数据。

    源数据为单个 HTML 页面内嵌的 DATA 对象（含 LEX/ART/FREQ/PH），
    此处仅提取 ART 中类型为 text 与 partb 的文章。

    @return 文章列表
    @author user-lwl
    @date 2026-12-17
    """
    path = SRC_DIR / "en1_reading.html"
    raw = path.read_text(encoding="utf-8")
    start = raw.find("const DATA=")
    if start < 0:
        raise RuntimeError("未在英语一精读数据中找到 DATA 对象")
    start += len("const DATA=")
    # 扫描括号匹配，提取完整 JSON 对象
    depth = 0
    in_string = False
    escaped = False
    end = None
    for pos in range(start, len(raw)):
        ch = raw[pos]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
            if depth == 0:
                end = pos + 1
                break
    if end is None:
        raise RuntimeError("解析英语一精读数据 DATA 失败")
    data = json.loads(raw[start:end])

    articles: list[dict[str, Any]] = []
    for art in data.get("ART", []):
        kind = art.get("ty")
        if kind not in ("text", "partb"):
            continue
        year = int(art["y"])
        art_id = art.get("id") or f"{year}-{kind}"
        is_part_b = kind == "partb"
        label_raw = str(art.get("lb") or "")
        if is_part_b:
            section, section_key = "阅读理解 Part B", "partB"
            label = "新题型"
            m = re.search(r"(\d+)", label_raw)
            if m and "text" in label_raw.lower():
                label = f"Text {m.group(1)}"
        else:
            section, section_key = "阅读理解 Part A", "partA"
            m = re.search(r"(\d+)", label_raw)
            label = f"Text {m.group(1)}" if m else (label_raw or "Text")

        paragraphs: list[dict[str, Any]] = []
        sentences: list[dict[str, Any]] = []
        for pid, para in enumerate(art.get("p") or []):
            sent_texts: list[str] = []
            sent_zhs: list[str] = []
            for sent in para:
                text = html_fragment_to_text(sent.get("h") or "")
                zh = clean_inline(str(sent.get("z") or ""))
                if not text or is_placeholder_paragraph(text):
                    continue
                if not re.search(r"[A-Za-z]", text):
                    continue
                if zh and re.fullmatch(r"\[\d+\]", zh):
                    zh = ""
                sent_texts.append(text)
                sent_zhs.append(zh)
                sentences.append({"text": text, "zh": zh or None, "pid": pid})
            if not sent_texts:
                continue
            para_text = " ".join(sent_texts)
            para_zh = join_sentence_translations(sent_zhs)
            if is_placeholder_paragraph(para_text):
                continue
            paragraphs.append({"en": para_text, "zh": para_zh})

        custom_title = clean_inline(str(art.get("ti") or ""))
        if not custom_title:
            if is_part_b:
                title = f"{year} 年考研英语（一）新题型 Part B"
            else:
                title = f"{year} 年考研英语（一）阅读理解 {label}"
        else:
            title = custom_title

        # 新题型若缺少参考译文段落时，只要英文完整即可
        article = make_article(
            article_id=f"en1-{art_id}",
            year=year,
            exam="英语（一）",
            exam_key="en1",
            section=section,
            section_key=section_key,
            label=label,
            title=title,
            title_is_custom=bool(custom_title),
            paragraphs=paragraphs,
            sentences=sentences,
        )
        articles.append(article)
    return articles


def load_en2_modern() -> list[dict[str, Any]]:
    """
    解析英语（二）2010-2026 全量结构化数据。

    每个年份一个 JSON 文件，包含 texts（Part A 四篇）与 part_b（新题型）。

    @return 文章列表
    @author user-lwl
    @date 2026-12-17
    """
    articles: list[dict[str, Any]] = []
    for year in range(2010, 2027):
        path = SRC_DIR / "en2" / f"{year}.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        # 阅读理解 Part A：Text 1-4
        for text in data.get("texts") or []:
            text_id = int(text.get("text_id") or 0)
            paragraphs: list[dict[str, Any]] = []
            sentences: list[dict[str, Any]] = []
            for pid, para in enumerate(text.get("paragraphs") or []):
                en = clean_inline(para.get("text") or "")
                if not en:
                    continue
                zh = clean_inline(para.get("translation") or "") or None
                paragraphs.append({"en": en, "zh": zh})
            for sent in text.get("sentences") or []:
                en = clean_inline(sent.get("text") or "")
                if not en:
                    continue
                zh = clean_inline(sent.get("translation") or "") or None
                sentences.append({"text": en, "zh": zh, "pid": int(sent.get("pid") or 0)})
            articles.append(
                make_article(
                    article_id=f"en2-{year}-text{text_id}",
                    year=year,
                    exam="英语（二）",
                    exam_key="en2",
                    section="阅读理解 Part A",
                    section_key="partA",
                    label=f"Text {text_id}",
                    title=f"{year} 年考研英语（二）阅读理解 Text {text_id}",
                    title_is_custom=False,
                    paragraphs=paragraphs,
                    sentences=sentences,
                )
            )

        # 阅读理解 Part B：新题型
        pb = data.get("part_b") or {}
        if pb:
            custom_title = clean_inline(str(pb.get("article_title") or ""))
            paragraphs = []
            for para in pb.get("paragraphs") or []:
                en = clean_inline(str(para.get("text") or ""))
                if not en:
                    continue
                # 跳过仅含“（41）______”的题号占位段
                stripped = re.sub(r"\(\d+\)\s*_+|_+|\s+", "", en)
                if not stripped:
                    continue
                # 小标题类新题型首段常为文章标题，已作为标题展示则不再重复
                if custom_title and en.strip().strip("“”\"'").lower() == custom_title.strip().lower():
                    continue
                zh = clean_inline(str(para.get("translation") or "")) or None
                if zh and re.match(r"^【第\s*\d+\s*题】", zh):
                    zh = None
                paragraphs.append({"en": en, "zh": zh})
            title = custom_title or f"{year} 年考研英语（二）新题型 Part B"
            articles.append(
                make_article(
                    article_id=f"en2-{year}-partb",
                    year=year,
                    exam="英语（二）",
                    exam_key="en2",
                    section="阅读理解 Part B",
                    section_key="partB",
                    label="新题型",
                    title=title,
                    title_is_custom=bool(custom_title),
                    paragraphs=paragraphs,
                    sentences=[],
                )
            )
    return articles


def load_en1_early() -> list[dict[str, Any]]:
    """
    解析 2000-2009 年考研英语阅读文本（Markdown 格式）。

    2000-2001 年 Part A 有 5 篇；2002-2004 年 Part A 有 4 篇；
    2005-2009 年 Text5 文件为新题型 Part B。

    @return 文章列表
    @author user-lwl
    @date 2026-12-17
    """
    articles: list[dict[str, Any]] = []
    for year in range(2000, 2010):
        # 2005-2009 年第 5 个文件为新题型 Part B
        max_idx = 5 if year in (2000, 2001) or year >= 2005 else 4
        for idx in range(1, max_idx + 1):
            path = SRC_DIR / "en1_old" / f"{year}_Text{idx}.md"
            if not path.exists():
                raise FileNotFoundError(f"缺少源文件：{path}")
            raw = path.read_text(encoding="utf-8")
            # 截取 ^^^article 到下一个 ^^^ 标记之间的正文
            marker = re.search(r"\^\^\^article\s*", raw)
            if marker:
                body = raw[marker.end():]
            else:
                body = raw
            next_marker = re.search(r"^\^\^\^\w+", body, flags=re.M)
            if next_marker:
                body = body[:next_marker.start()]
            # 去掉 YAML frontmatter（万一没有 article 标记）
            body = re.sub(r"\A---\s*\n.*?\n---\s*\n", "", body, flags=re.S)
            paragraphs: list[dict[str, Any]] = []
            for block in re.split(r"\n\s*\n", body):
                block = block.strip()
                if not block:
                    continue
                # 跳过 **Passage 1** 这类篇目标题行
                if re.fullmatch(r"\*\*(Passage|Text)\s*\d+\*\*", block, flags=re.I):
                    continue
                para = strip_latex_or_markdown_inline(block.replace("\n", " "))
                # 去掉末尾词数标记，如 ［429 words］ / [429 words]
                para = re.sub(r"\s*[［\[（(]\s*\d+\s*words?\s*[］\]）)]\s*$", "", para, flags=re.I)
                para = re.sub(r"^\*\*.*?\*\*\s*", "", para) if re.fullmatch(r"\*\*.*?\*\*", block) else para
                if para:
                    paragraphs.append({"en": para, "zh": None})
            is_part_b = year >= 2005 and idx == 5
            if is_part_b:
                section, section_key, label = "阅读理解 Part B", "partB", "新题型"
                title = f"{year} 年考研英语（2010 年前）新题型 Part B"
            else:
                section, section_key, label = "阅读理解 Part A", "partA", f"Text {idx}"
                title = f"{year} 年考研英语（2010 年前）阅读理解 {label}"
            articles.append(
                make_article(
                    article_id=f"old-{year}-{'partb' if is_part_b else 'text' + str(idx)}",
                    year=year,
                    exam="英语（2010 年前）",
                    exam_key="old",
                    section=section,
                    section_key=section_key,
                    label=label,
                    title=title,
                    title_is_custom=False,
                    paragraphs=paragraphs,
                    sentences=[],
                )
            )
    return articles


def sort_key(article: dict[str, Any]) -> tuple[int, int, int, int]:
    """
    生成文章排序键：年份倒序、英语一/二/2010 年前、Part A/Part B、篇目序号。

    @param article 文章字典
    @return 排序元组
    @author user-lwl
    @date 2026-12-17
    """
    exam_order = {"en1": 0, "en2": 1, "old": 2}
    section_order = {"partA": 0, "partB": 1}
    m = re.search(r"(\d+)", article.get("label") or "")
    label_order = int(m.group(1)) if m else 9
    return (-int(article["year"]), exam_order.get(article["exam_key"], 9), section_order.get(article["section_key"], 9), label_order)


def validate_articles(articles: list[dict[str, Any]]) -> None:
    """
    对构建结果执行完整性与质量校验。

    @param articles 文章列表
    @raises RuntimeError 校验不通过时抛出
    @author user-lwl
    @date 2026-12-17
    """
    ids = [a["id"] for a in articles]
    if len(ids) != len(set(ids)):
        raise RuntimeError("存在重复的文章 ID")
    # 每年份、每场考试必须包含 4 篇 Part A
    grouped: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for art in articles:
        grouped[(art["exam_key"], art["year"])].append(art)
    for year in range(2000, 2027):
        if year < 2010:
            exams = ["old"]
        else:
            exams = ["en1", "en2"]
        for exam in exams:
            items = grouped[(exam, year)]
            part_a = [x for x in items if x["section_key"] == "partA"]
            if len(part_a) != (5 if year in (2000, 2001) and exam == "old" else 4):
                raise RuntimeError(f"{exam}-{year} Part A 篇数异常：{len(part_a)}")
            if year >= 2005 and not [x for x in items if x["section_key"] == "partB"]:
                raise RuntimeError(f"{exam}-{year} 缺少 Part B")
    # 逐篇检查段落数与英文占比
    for art in articles:
        if len(art["paragraphs"]) < 2:
            raise RuntimeError(f"文章 {art['id']} 段落数过少：{len(art['paragraphs'])}")
        for para in art["paragraphs"]:
            letters = len(re.findall(r"[A-Za-z]", para["en"]))
            # 新题型中允许出现简短的小标题段落（如 Better hiring practices），
            # 但不能出现空段或明显残缺的碎片。
            if letters < 2 or (letters < 30 and (len(para["en"].split()) > 7 or not para["en"][:1].isupper())):
                raise RuntimeError(f"文章 {art['id']} 存在过短或异常段落：{para['en'][:60]!r}")
            if "^^^" in para["en"] or "\\cloze" in para["en"]:
                raise RuntimeError(f"文章 {art['id']} 段落包含未清理的标记")


def main() -> int:
    """
    构建并写出内置文章库。

    @return 进程退出码，0 表示成功
    @author user-lwl
    @date 2026-12-17
    """
    print("开始解析英语（一）2010-2026 ...")
    en1 = load_en1_modern()
    print(f"  英语（一）2010-2026：{len(en1)} 篇")
    print("开始解析英语（二）2010-2026 ...")
    en2 = load_en2_modern()
    print(f"  英语（二）2010-2026：{len(en2)} 篇")
    print("开始解析 2000-2009 年真题 ...")
    old = load_en1_early()
    print(f"  2000-2009：{len(old)} 篇")

    articles = sorted(en1 + en2 + old, key=sort_key)
    validate_articles(articles)

    payload = {
        "version": 1,
        "generated_at": "2026-12-17",
        "coverage": "2000-2026",
        "sources": SOURCE_NOTES,
        "count": len(articles),
        "articles": articles,
    }
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # 打印统计摘要
    stat: dict[tuple[str, str], int] = defaultdict(int)
    ref_count = 0
    for art in articles:
        stat[(art["exam"], art["section"])] += 1
        ref_count += 1 if art["has_reference_translation"] else 0
    print(f"已生成：{OUT_FILE}（{OUT_FILE.stat().st_size / 1024 / 1024:.2f} MB）")
    print(f"文章总数：{len(articles)}，含参考译文：{ref_count}，在线翻译兜底：{len(articles) - ref_count}")
    for key in sorted(stat):
        print(f"  {key[0]} / {key[1]}：{stat[key]} 篇")
    return 0


if __name__ == "__main__":
    sys.exit(main())
