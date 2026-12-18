# -*- coding: utf-8 -*-
"""
文本工具与文章模型的单元测试。

作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

from readtrans import __author__, __copyright__, __version__
from readtrans.models import Article, Paragraph, Sentence, normalize_title
from readtrans.textutil import (
    classify_selection,
    clean_selection,
    escape_html,
    join_lines,
    make_cache_key,
    normalize_apostrophes,
    normalize_for_match,
    paragraphs_to_text,
    short_text,
    split_chunks,
    split_paragraphs,
    word_count,
)


def test_version_and_author_metadata():
    """版本、作者与版权信息应存在且一致。"""
    assert __version__
    assert __author__ == "user-lwl"
    assert "user-lwl" in __copyright__


def test_normalize_helpers():
    """换行、撇号与空格规范化。"""
    assert normalize_apostrophes("don’t  it‘s") == "don't  it's"
    assert normalize_for_match("  Hello,\n\tWORLD!! ") == "hello, world!!"
    assert word_count("Hello world, again!") == 3
    assert make_cache_key("Hello  World") == make_cache_key("Hello\nWorld")


def test_paragraphs_round_trip():
    """段落拆分、合并与短文本截断。"""
    raw = "First paragraph line one\nline two.\n\n\n  Second paragraph.  "
    paragraphs = split_paragraphs(raw)
    assert len(paragraphs) == 2
    assert paragraphs[0] == "First paragraph line one line two."
    assert paragraphs[1] == "Second paragraph."
    text = paragraphs_to_text(["A", "B"])
    assert text == "A\n\nB"
    assert join_lines(["hello", "world"]) == "hello world"
    assert short_text("abcdefghij", 5) == "abcd…"
    assert short_text("abc", 5) == "abc"
    assert escape_html("<a & 'b'>") == "&lt;a &amp; 'b'&gt;"


def test_classify_selection():
    """选区分类：空、单词、短语、句子。"""
    assert classify_selection("   ") == ("empty", "")
    assert classify_selection("  abandon.\n") == ("word", "abandon")
    assert classify_selection("look after") == ("phrase", "look after")
    assert classify_selection("Reading makes people wise.")[0] == "sentence"
    assert clean_selection("  ‘word’  ") == "‘word’"


def test_split_chunks_keeps_text():
    """长文本分块后拼回应保持原内容。"""
    text = " ".join(f"Sentence number {i} is here." for i in range(200))
    chunks = split_chunks(text, limit=400)
    assert len(chunks) > 1
    assert all(len(c) <= 400 for c in chunks)
    assert " ".join(chunks) == text


def test_article_create_user_and_display():
    """用户文章模型：词数、位置描述、展示标题与派生标记。"""
    article = Article.create_user(
        title="  My   Article ",
        paragraphs=["First paragraph.", " ", "Second paragraph."],
        original_filename="demo.txt",
        format=".TXT",
    )
    assert article.title == "My   Article" or article.title.strip() == "My   Article"
    assert article.is_user and not article.is_builtin
    assert len(article.paragraphs) == 2
    assert article.word_count == 4
    assert article.format == "txt"
    assert not article.has_reference_translation
    assert "我的导入" in article.location_text
    assert "TXT" in article.location_text
    assert article.display_title().strip() == "My   Article"


def test_builtin_old_exam_normalized_to_english():
    """2010 年前不分英语一/二的旧年份科目统一显示为“英语”。"""
    article = Article(
        id="old-2009-text1",
        title="2009 年考研英语阅读理解 Text 1",
        paragraphs=[Paragraph(en="Hello world.", zh="你好世界。")],
        source="builtin",
        year=2009,
        exam="英语（2010 年前）",
        exam_key="old",
        section="阅读理解 Part A",
        section_key="partA",
        label="Text 1",
    )
    assert article.exam == "英语"
    assert article.location_text == "2009 · 英语 · 阅读理解 Part A · Text 1"


def test_builtin_article_title_fallback_and_normalize_title():
    """内置文章无标题时回退为位置描述；标题清理限制长度。"""
    article = Article(
        id="x",
        title="",
        paragraphs=[Paragraph(en="Hello world.", zh="你好世界。")],
        source="builtin",
        year=2020,
        exam="英语（一）",
        exam_key="en1",
        section="阅读理解 Part A",
        section_key="partA",
        label="Text 1",
        title_is_custom=True,
        sentences=[Sentence(text="Hello world.", zh="你好世界。", pid=0)],
    )
    assert article.is_builtin
    assert article.has_reference_translation
    assert article.display_title() == "2020 · 英语（一） · 阅读理解 Part A · Text 1 阅读文章"
    assert normalize_title("   ") == "未命名文章"
    assert len(normalize_title("x" * 200)) == 120
