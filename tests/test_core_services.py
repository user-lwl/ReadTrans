# -*- coding: utf-8 -*-
"""
导入解析、存储层、词典、翻译与参考译文的单元测试。

作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from readtrans.dictionary import DictionaryService, OfflineDictionary
from readtrans.importers import (
    SUPPORTED_EXTENSIONS,
    ArticleImportError,
    extract_docx_paragraphs,
    markdown_to_paragraphs,
    parse_file,
)
from readtrans.models import Article, Paragraph, Sentence
from readtrans.reference import ReferenceIndex
from readtrans.storage import (
    AppData,
    CacheStore,
    LibraryStore,
    SettingsStore,
    VocabStore,
)
from readtrans.translator import (
    BaseProvider,
    TranslationError,
    TranslationResult,
    TranslationService,
)

ROOT = Path(__file__).resolve().parent.parent
BUILTIN_PATH = ROOT / "resources" / "builtin_articles.json"
DICT_PATH = ROOT / "resources" / "dict.db"
SAMPLE_DOC = ROOT / ".cache" / "fixtures" / "sample_2020.doc"


# ----------------------------------------------------------------------
# 导入解析
# ----------------------------------------------------------------------
def test_supported_extensions_and_missing_file(tmp_path):
    """支持格式列表完整；不存在/空文件/不支持格式给出明确错误。"""
    for ext in ("txt", "md", "markdown", "docx", "doc", "pdf"):
        assert ext in SUPPORTED_EXTENSIONS
    with pytest.raises(ArticleImportError, match="文件不存在"):
        parse_file(tmp_path / "missing.txt")
    empty = tmp_path / "empty.txt"
    empty.write_text("", encoding="utf-8")
    with pytest.raises(ArticleImportError, match="为空"):
        parse_file(empty)
    exe = tmp_path / "a.exe"
    exe.write_bytes(b"MZ\x90\x00")
    with pytest.raises(ArticleImportError, match="暂不支持"):
        parse_file(exe)


def test_import_txt_utf8_and_gbk(tmp_path):
    """纯文本导入：自动识别 UTF-8 与 GBK 编码并分段。"""
    text = "Reading makes people wise.\n\nIt opens a window to the world."
    utf8_file = tmp_path / "utf8.txt"
    utf8_file.write_text(text, encoding="utf-8")
    doc = parse_file(utf8_file)
    assert doc.title == "utf8"
    assert doc.format == "txt"
    assert doc.paragraphs == [
        "Reading makes people wise.",
        "It opens a window to the world.",
    ]
    gbk_file = tmp_path / "gbk.txt"
    gbk_file.write_bytes("Learning never stops.\n\nPractice makes perfect.".encode("gbk"))
    doc_gbk = parse_file(gbk_file)
    assert len(doc_gbk.paragraphs) == 2


def test_import_markdown_strips_markup(tmp_path):
    """Markdown 导入去除标题、强调、链接与代码块标记。"""
    md = tmp_path / "lesson.md"
    md.write_text(
        "# A Title\n\nThis is **bold** and *italic* with [a link](https://example.com).\n\n- item one\n- item two\n\n```\ncode line\n```\n",
        encoding="utf-8",
    )
    doc = parse_file(md)
    body = "\n".join(doc.paragraphs)
    assert "**" not in body and "```" not in body and "https://example.com" not in body
    assert "bold" in body and "a link" in body
    assert markdown_to_paragraphs("Plain text.") == ["Plain text."]


def test_import_docx_with_table(tmp_path):
    """docx 导入包含段落与表格文本，且保持文档顺序。"""
    docx = pytest.importorskip("docx")
    path = tmp_path / "article.docx"
    document = docx.Document()
    document.add_heading("Economy Report", level=1)
    document.add_paragraph("The global economy is changing rapidly.")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Inflation"
    table.cell(0, 1).text = "remains a concern for many families."
    document.add_paragraph("Policymakers must respond carefully.")
    document.save(str(path))
    paragraphs = extract_docx_paragraphs(path)
    joined = " ".join(paragraphs)
    assert "The global economy is changing rapidly." in joined
    assert "Inflation" in joined and "remains a concern" in joined
    assert "Policymakers must respond carefully." in joined
    assert paragraphs.index("The global economy is changing rapidly.") < len(paragraphs) - 1
    doc = parse_file(path)
    assert doc.format == "docx"
    assert doc.original_filename == "article.docx"


def test_import_pdf_text_extraction(tmp_path, make_pdf):
    """PDF 导入可提取英文正文（使用 pypdf，不依赖 PyMuPDF）。"""
    path = make_pdf(
        "paper.pdf",
        [
            "Artificial intelligence is transforming modern education.",
            "Students can use intelligent tutors to practice reading skills.",
            "Teachers remain essential for guiding deep understanding.",
        ],
    )
    doc = parse_file(path)
    assert doc.format == "pdf"
    body = " ".join(doc.paragraphs)
    assert "Artificial intelligence is transforming modern education." in body
    assert "Teachers remain essential" in body


def test_import_failed_pdf_releases_file_lock(tmp_path):
    """损坏 PDF 导入失败后应立即释放文件句柄，避免原文件在 Windows 上被锁定。"""
    path = tmp_path / "corrupt.pdf"
    path.write_bytes(b"%PDF-1.4\n" + bytes(range(1, 256)))
    with pytest.raises(ArticleImportError, match="PDF"):
        parse_file(path)
    # 若句柄未释放，Windows 上 replace/rename 会抛 PermissionError
    moved = tmp_path / "renamed.pdf"
    path.replace(moved)
    assert moved.exists()


def test_import_rejects_binary_or_garbled_text(tmp_path):
    """二进制或乱码内容伪装为 txt/md/doc 时应被拒绝，合法文本仍可正常导入。"""
    binary = b"SQLite format 3\x00" + b"\x00" * 20 + b"junk" * 50
    for ext in ("md", "markdown", "txt", "doc"):
        path = tmp_path / f"binary.{ext}"
        path.write_bytes(binary)
        with pytest.raises(ArticleImportError):
            parse_file(path)
    # 无 NUL 但含大量非法 UTF-8 序列的随机二进制字节
    garbage = bytes(b for b in range(1, 256)) * 2
    for ext in ("txt", "md", "doc"):
        path = tmp_path / f"garbage.{ext}"
        path.write_bytes(garbage)
        with pytest.raises(ArticleImportError):
            parse_file(path)
    ok = tmp_path / "ok.md"
    ok.write_text("# Title\n\nReading makes people wise and calm every day.", encoding="utf-8")
    assert len(parse_file(ok).paragraphs) == 2


@pytest.mark.skipif(not SAMPLE_DOC.exists(), reason="缺少 .doc 测试样本")
def test_import_legacy_doc_ole(tmp_path):
    """旧版 OLE .doc 文件无需 Office 即可解析。"""
    target = tmp_path / "sample_2020.doc"
    shutil.copyfile(SAMPLE_DOC, target)
    doc = parse_file(target)
    assert doc.format in ("doc", "docx")
    assert len(doc.paragraphs) >= 10
    body = " ".join(doc.paragraphs)
    assert len(body) > 1000
    assert "Directions" in body or "Section" in body or "Text" in body


def test_import_rtf_disguised_as_doc(tmp_path):
    """伪装成 .doc 的 RTF 文件按实际格式解析。"""
    rtf = r"{\rtf1\ansi This is a short English article written in RTF format.\par It has two paragraphs for testing.}"
    path = tmp_path / "fake.doc"
    path.write_bytes(rtf.encode("ascii"))
    doc = parse_file(path)
    assert len(doc.paragraphs) == 2
    assert "RTF format" in doc.paragraphs[0]


# ----------------------------------------------------------------------
# 存储层
# ----------------------------------------------------------------------
def test_builtin_library_is_readonly_and_valid(app_data):
    """内置题库只读、数量与分布正确，且现代文章均有参考译文。"""
    lib = app_data.library
    builtin = lib.builtin_articles
    assert len(builtin) == 217
    years = {a.year for a in builtin}
    assert min(years) == 2000 and max(years) == 2026
    with_translation = [a for a in builtin if a.has_reference_translation]
    assert len(with_translation) == 170
    assert all(a.is_builtin for a in builtin)
    assert all(a.paragraphs for a in builtin)
    # 现代文章均有逐段中文
    for article in builtin:
        if article.year >= 2010:
            assert all(p.zh for p in article.paragraphs), article.id
        else:
            assert not any(p.zh for p in article.paragraphs), article.id
    sample = builtin[0]
    with pytest.raises(PermissionError):
        lib.update_user_article(sample.id, "标题", ["Body"])
    with pytest.raises(PermissionError):
        lib.rename_user_article(sample.id, "标题")
    with pytest.raises(PermissionError):
        lib.delete_user_article(sample.id)


def test_user_article_crud_and_persistence(tmp_path, app_data):
    """用户文章新增、查询、更新、重命名、删除与重启后持久化。"""
    lib = app_data.library
    created = lib.add_user_article("My Essay", ["First line.", "Second line."], original_filename="essay.txt", format="txt")
    assert created.is_user and created.id
    assert len(lib.user_articles) == 1
    assert lib.get(created.id) is not None
    updated = lib.update_user_article(created.id, "New Title", ["Changed paragraph."])
    assert updated.title == "New Title"
    assert updated.paragraphs[0].en == "Changed paragraph."
    renamed = lib.rename_user_article(created.id, "Renamed")
    assert renamed.title == "Renamed"
    with pytest.raises((KeyError, ValueError)):
        lib.update_user_article(created.id, "x", [])

    # 重新加载同一数据目录验证持久化
    data2 = AppData.create(data_dir=app_data.data_dir, builtin_path=BUILTIN_PATH, dict_path=DICT_PATH)
    assert len(data2.library.user_articles) == 1
    assert data2.library.user_articles[0].title == "Renamed"

    lib.delete_user_article(created.id)
    assert lib.user_articles == []
    with pytest.raises(KeyError):
        lib.delete_user_article(created.id)


def test_corrupt_user_json_recovered(app_data, tmp_path):
    """损坏的用户文章文件不会导致启动失败，并保留损坏备份。"""
    user_path = app_data.data_dir / "user_articles.json"
    user_path.write_text("{not valid json", encoding="utf-8")
    lib = LibraryStore(BUILTIN_PATH, user_path)
    assert lib.user_articles == []
    assert len(lib.builtin_articles) == 217
    backups = list(app_data.data_dir.glob("user_articles.json.*"))
    assert backups, "应保留损坏文件备份"


def test_missing_builtin_library_allowed(tmp_path):
    """本地未提供内置文章库时应用仍可加载，并能正常管理用户文章。"""
    lib = LibraryStore(tmp_path / "missing_builtin.json", tmp_path / "user_articles.json")
    assert lib.builtin_articles == []
    assert lib.user_articles == []
    created = lib.add_user_article("Imported", ["Reading makes people wise."])
    assert lib.get(created.id) is not None
    assert len(lib.user_articles) == 1


def test_library_write_failure_rolls_back_state(tmp_path, monkeypatch):
    """用户文章库写入磁盘失败时应回滚内存状态，保持内存与磁盘一致。"""
    lib = LibraryStore(BUILTIN_PATH, tmp_path / "user_articles.json")
    created = lib.add_user_article("Original", ["Original English paragraph for testing."])
    saved = json.loads((tmp_path / "user_articles.json").read_text(encoding="utf-8"))
    assert len(saved["articles"]) == 1

    def _fail_write(*_args, **_kwargs):
        raise OSError("磁盘空间不足")

    monkeypatch.setattr("readtrans.storage.atomic_write_json", _fail_write)
    with pytest.raises(OSError):
        lib.add_user_article("Fail Add", ["Should not be added."])
    assert [a.title for a in lib.user_articles] == ["Original"]
    with pytest.raises(OSError):
        lib.update_user_article(created.id, "Changed", ["Changed paragraph."])
    assert lib.get(created.id).title == "Original"
    assert lib.get(created.id).paragraphs[0].en == "Original English paragraph for testing."
    with pytest.raises(OSError):
        lib.delete_user_article(created.id)
    assert lib.get(created.id) is not None
    # 恢复写入后删除可正常持久化
    monkeypatch.undo()
    lib.delete_user_article(created.id)
    assert lib.get(created.id) is None
    stored = json.loads((tmp_path / "user_articles.json").read_text(encoding="utf-8"))
    assert stored["articles"] == []


def test_settings_vocab_cache(tmp_path, monkeypatch):
    """设置、生词本与翻译缓存的读写与上限。"""
    settings = SettingsStore(tmp_path / "settings.json")
    assert settings.get("article_font_size") == 21
    assert settings.get("translation_mode") == "offline"
    settings.set("article_font_size", 99)
    assert 16 <= settings.get("article_font_size") <= 34
    settings.update(last_article_id="abc", translation_mode="online")
    assert settings.get("last_article_id") == "abc"
    assert settings.get("translation_mode") == "online"
    reloaded = SettingsStore(tmp_path / "settings.json")
    assert reloaded.get("last_article_id") == "abc"
    assert reloaded.get("translation_mode") == "online"
    # 非法配置值回退为离线
    (tmp_path / "settings.json").write_text('{"translation_mode": "invalid"}', encoding="utf-8")
    invalid = SettingsStore(tmp_path / "settings.json")
    assert invalid.get("translation_mode") == "offline"

    vocab = VocabStore(tmp_path / "vocab.json")
    with pytest.raises(ValueError):
        vocab.add("  ")
    entry = vocab.add("abandon", phonetic="/ə'bændən/", translation="v. 放弃", article_id="a1", article_title="T", context="Never abandon hope.")
    assert entry["word"] == "abandon"
    assert vocab.count() == 1 and vocab.contains("abandon")
    vocab.add("abandon", translation="v. 放弃；抛弃")
    assert vocab.count() == 1
    assert "抛弃" in vocab.entries()[0]["translation"]
    assert vocab.remove("abandon") is True
    assert vocab.remove("abandon") is False
    vocab.add("one")
    vocab.add("two")
    vocab.clear()
    assert vocab.count() == 0

    cache = CacheStore(tmp_path / "cache.json")
    cache.set("Reading makes people wise.", "读书使人聪明。", "测试通道")
    hit = cache.get("Reading  makes people wise.")
    assert hit["dst"] == "读书使人聪明。"
    assert cache.get("unknown") is None
    monkeypatch.setattr("readtrans.storage.MAX_CACHE_ENTRIES", 5)
    for i in range(12):
        cache.set(f"source {i}", f"译文 {i}", "p")
    stored = json.loads((tmp_path / "cache.json").read_text(encoding="utf-8"))["entries"]
    assert len(stored) == 5
    cache.clear()
    assert cache.get("Reading makes people wise.") is None


def test_corrupt_vocab_cache_and_settings_tolerated(tmp_path, monkeypatch):
    """损坏的窗口尺寸、生词时间与缓存项不应导致启动失败或淘汰异常。"""
    settings_path = tmp_path / "settings.json"
    settings_path.write_text(
        json.dumps(
            {
                "window_width": "abc",
                "window_height": None,
                "auto_lookup": "0",
                "left_panel_visible": "false",
                "article_font_size": "22",
            }
        ),
        encoding="utf-8",
    )
    settings = SettingsStore(settings_path)
    assert settings.get("window_width") == 0 and settings.get("window_height") == 0
    assert settings.get("auto_lookup") is False and settings.get("left_panel_visible") is False
    assert settings.get("article_font_size") == 22

    vocab_path = tmp_path / "vocab_bad.json"
    vocab_path.write_text(
        json.dumps({"entries": [{"word": "a", "added_at": 123}, {"word": "b", "added_at": "2026-01-01"}]}),
        encoding="utf-8",
    )
    vocab = VocabStore(vocab_path)
    assert [entry["word"] for entry in vocab.entries()] == ["b", "a"]
    assert vocab.contains("a")

    cache_path = tmp_path / "cache_bad.json"
    entries = {f"k{i}": {"src": "x", "dst": "y", "provider": "p", "ts": i} for i in range(10)}
    entries["bad"] = "not-a-dict"
    entries["badts"] = {"src": "x", "dst": "y", "provider": "p", "ts": "oops"}
    cache_path.write_text(json.dumps({"version": 1, "entries": entries}), encoding="utf-8")
    cache = CacheStore(cache_path)
    assert "bad" not in cache._entries
    monkeypatch.setattr("readtrans.storage.MAX_CACHE_ENTRIES", 3)
    cache.set("fresh source", "新译文", "p")
    assert len(cache._entries) == 3
    assert cache.get("fresh source")["dst"] == "新译文"


# ----------------------------------------------------------------------
# 词典与参考译文
# ----------------------------------------------------------------------
@pytest.fixture(scope="module")
def dictionary():
    """离线词典服务（模块级共享，测试结束关闭）。"""
    service = DictionaryService(DICT_PATH)
    yield service
    service.close()


def test_offline_dictionary_lookup(dictionary):
    """离线词典：基础词、大小写、所有格、词形还原与未收录词。"""
    direct = dictionary.lookup_local("abandon")
    assert direct is not None
    assert "放弃" in direct.brief_meaning()
    assert direct.phonetic_display
    assert "考研" in direct.tag_labels() or "四级" in direct.tag_labels()
    assert dictionary.lookup_local("Abandoned") is not None
    assert dictionary.lookup_local("studies") is not None
    possessive = dictionary.lookup_local("Sotheby’s")
    assert possessive is not None
    assert dictionary.lookup_local("serendipity") is not None
    assert dictionary.lookup_local("zzzzqqqq") is None
    assert dictionary.lookup_local("") is None


def test_offline_dictionary_sqlite_contents():
    """词典数据库表结构与元信息完整。"""
    raw = OfflineDictionary(DICT_PATH)
    try:
        stats = raw.stats()
        assert int(stats.get("entries", 0)) >= 60000
        assert int(stats.get("forms", 0)) >= 40000
    finally:
        raw.close()


def test_reference_index_lookup(app_data):
    """内置参考译文：句子、段落与未匹配文本。"""
    article = next(a for a in app_data.library.builtin_articles if a.id == "en1-2020-text1")
    index = ReferenceIndex(article)
    assert article.has_reference_translation
    sentence = next(s for s in article.sentences if s.zh)
    zh, kind = index.lookup(sentence.text)
    assert zh == sentence.zh and kind == "sentence"
    # 空白与大小写变化仍可匹配
    zh2, kind2 = index.lookup("  " + sentence.text.upper() + "  ")
    assert zh2 == sentence.zh and kind2 == "sentence"
    para = next(p for p in article.paragraphs if p.zh)
    zh3, kind3 = index.lookup(para.en)
    assert zh3 == para.zh and kind3 in ("sentence", "paragraph")
    assert index.lookup("This sentence does not exist in the article at all.") == (None, "")
    translated = index.paragraph_translations()
    assert len(translated) == len(article.paragraphs)
    assert all(translated)


# ----------------------------------------------------------------------
# 翻译服务
# ----------------------------------------------------------------------
class _EchoProvider(BaseProvider):
    """测试用翻译通道：返回固定前缀译文。"""

    label = "测试通道"

    def __init__(self, fail: bool = False):
        self.fail = fail
        self.calls: list[str] = []

    def translate_chunk(self, text: str) -> str:
        self.calls.append(text)
        if self.fail:
            raise RuntimeError("模拟失败")
        return f"译文:{text}"


def test_translation_service_cache_and_fallback(tmp_path):
    """翻译服务：缓存命中、失败切换通道、全部失败抛出统一异常。"""
    cache = CacheStore(tmp_path / "cache.json")
    failing = _EchoProvider(fail=True)
    working = _EchoProvider()
    service = TranslationService(cache=cache, providers=[failing, working])
    result = service.translate("Reading makes people wise.")
    assert isinstance(result, TranslationResult)
    assert result.text == "译文:Reading makes people wise."
    assert result.provider == "测试通道"
    assert result.cached is False
    assert failing.calls and working.calls
    # 第二次命中缓存，不再调用通道
    working.calls.clear()
    cached = service.translate("Reading  makes people wise.")
    assert cached.cached is True and cached.text == result.text
    assert working.calls == []

    broken = TranslationService(cache=None, providers=[_EchoProvider(fail=True)])
    with pytest.raises(TranslationError):
        broken.translate("Hello world.")
    # 非英文文本直接返回原文
    assert broken.translate("中文内容").text == "中文内容"
    assert broken.translate("   ").text == ""
