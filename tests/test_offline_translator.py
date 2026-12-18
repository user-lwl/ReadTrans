# -*- coding: utf-8 -*-
"""
离线翻译引擎与离线翻译服务的单元测试。

覆盖模型文件完整性、分句与中文标点整理、本地推理输出中文、无网络调用、
任务取消、模型缺失报错以及缓存命中与默认离线通道。

作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import re
import socket
from pathlib import Path

import pytest

from readtrans.offline_translator import (
    OFFLINE_MODEL_DIR,
    OFFLINE_MODEL_FILES,
    OfflineTranslateError,
    OfflineTranslator,
    polish_chinese,
    split_clauses,
    split_for_translation,
)
from readtrans.paths import resource_path
from readtrans.storage import CacheStore
from readtrans.translator import (
    OfflineProvider,
    TranslationError,
    TranslationService,
)

ROOT = Path(__file__).resolve().parent.parent
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


@pytest.fixture(scope="module")
def translator():
    """模块级共享离线翻译引擎，避免重复加载模型。"""
    engine = OfflineTranslator()
    yield engine
    engine.close()


def test_model_files_present():
    """离线模型文件随资源目录完整提供。"""
    model_dir = resource_path(OFFLINE_MODEL_DIR)
    engine = OfflineTranslator(model_dir)
    assert engine.is_ready is True
    assert engine.missing_files() == []
    assert engine.is_loaded is False
    for name in OFFLINE_MODEL_FILES:
        assert (model_dir / name).is_file(), f"缺少模型文件：{name}"


def test_split_for_translation_and_clauses():
    """分句保留缩写与数字，过长句子继续切分；从句切分不拆数字。"""
    assert split_for_translation("") == []
    assert split_for_translation("  Reading   makes people wise.  ") == ["Reading makes people wise."]
    sentences = split_for_translation("Dr. Smith went to the U.S. in Jan. 2020. He was happy!")
    assert sentences == ["Dr. Smith went to the U.S. in Jan. 2020.", "He was happy!"]
    long_text = "word " * 120
    pieces = split_for_translation(long_text.strip(), max_chars=80)
    assert len(pieces) > 1
    assert all(len(piece) <= 80 for piece in pieces)

    clauses = split_clauses("He found that prices rose by 3,000 dollars, which surprised everyone!")
    assert clauses == ["He found that prices rose by 3,000 dollars", "which surprised everyone!"]
    assert split_clauses("No punctuation here") == ["No punctuation here"]


def test_polish_chinese():
    """整理模型输出：去除汉字间空格并将中文语境的半角标点转为全角。"""
    assert polish_chinese("阅读 使 人们 更明智.") == "阅读使人们更明智。"
    assert polish_chinese("学习,练习;复习:坚持!") == "学习，练习；复习：坚持！"
    assert polish_chinese("价格上涨了3,000美元, 让人惊讶!") == "价格上涨了3,000美元，让人惊讶！"
    assert polish_chinese("") == ""


def test_offline_translate_without_network(translator, monkeypatch):
    """离线推理输出中文且全程不创建网络连接。"""
    def _blocked(*args, **kwargs):
        raise AssertionError("离线翻译不应发起网络调用")

    monkeypatch.setattr(socket, "socket", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)

    result = translator.translate("Reading makes people wise.")
    assert result and CJK_RE.search(result)
    assert "阅读" in result
    assert translator.is_loaded is True

    # 非英文原样返回，空文本返回空字符串
    assert translator.translate("中文内容") == "中文内容"
    assert translator.translate("   ") == ""
    assert translator.translate("") == ""


def test_offline_translate_cancel(translator):
    """取消事件置位时抛出 TranslationCancelled。"""
    from readtrans.translator import TranslationCancelled

    event = __import__("threading").Event()
    event.set()
    with pytest.raises(TranslationCancelled):
        translator.translate("Reading makes people wise.", cancel_event=event)


def test_missing_model_files_raise_errors(tmp_path):
    """模型文件缺失时给出明确错误，服务层统一转为 TranslationError。"""
    engine = OfflineTranslator(tmp_path)
    assert engine.is_ready is False
    assert set(engine.missing_files()) == set(OFFLINE_MODEL_FILES)
    with pytest.raises(OfflineTranslateError, match="模型文件缺失"):
        engine.translate("Reading makes people wise.")

    provider = OfflineProvider(engine)
    with pytest.raises(TranslationError, match="模型文件缺失"):
        provider.translate_chunk("Reading makes people wise.")

    service = TranslationService(cache=None, providers=[provider])
    with pytest.raises(TranslationError, match="模型文件缺失"):
        service.translate("Reading makes people wise.")


def test_default_service_is_offline_with_cache(tmp_path, monkeypatch):
    """默认翻译服务仅使用离线通道，不创建网络连接，译文写入缓存并在二次查询时命中。"""
    def _blocked(*args, **kwargs):
        raise AssertionError("离线模式不应发起网络调用")

    monkeypatch.setattr(socket, "socket", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)

    service = TranslationService(cache=CacheStore(tmp_path / "cache.json"))
    assert service.mode == "offline"
    assert len(service.providers) == 1
    assert isinstance(service.providers[0], OfflineProvider)
    assert service.providers[0].label == "离线翻译"

    try:
        first = service.translate("Learning never stops.")
        assert CJK_RE.search(first.text)
        assert first.provider == "离线翻译"
        assert first.cached is False

        second = service.translate("Learning  never stops.")
        assert second.text == first.text
        assert second.cached is True
        assert second.provider == "离线翻译"
    finally:
        service.close()
