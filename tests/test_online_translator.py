# -*- coding: utf-8 -*-
"""
在线翻译引擎与翻译方式切换的单元测试。

通过模拟 MyMemory 在线接口响应验证译文解析、异常处理、任务取消、
在线优先与离线回退逻辑，以及翻译方式配置切换。

作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import re
import threading
import urllib.parse

import pytest

from readtrans import online_translator
from readtrans.online_translator import (
    MYMEMORY_URL,
    OnlineTranslateError,
    OnlineTranslator,
    translate_by_mymemory,
)
from readtrans.translator import (
    OfflineProvider,
    OnlineProvider,
    TranslationCancelled,
    TranslationError,
    TranslationService,
    normalize_translation_mode,
)

CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _patch_json(monkeypatch, handler):
    """替换在线 JSON 请求函数，记录请求地址并返回模拟数据。"""
    calls: list[str] = []

    def _fake(url: str, timeout: float = online_translator.HTTP_TIMEOUT):
        calls.append(url)
        return handler(url)

    monkeypatch.setattr(online_translator, "_request_json", _fake)
    return calls


def test_translate_by_mymemory_parsing(monkeypatch):
    """MyMemory 公共接口返回可正确解析并做 HTML 实体反转义。"""
    calls = _patch_json(
        monkeypatch,
        lambda url: {"responseData": {"translatedText": "读书使人明智&amp;快乐。"}},
    )
    result = translate_by_mymemory("Reading makes people wise.")
    assert result == "读书使人明智&快乐。"
    assert MYMEMORY_URL in calls[0]
    assert "langpair=en|zh-CN" in urllib.parse.unquote_plus(calls[0])
    assert "Reading makes people wise." in urllib.parse.unquote_plus(calls[0])


def test_online_translator_errors(monkeypatch):
    """在线接口失败、返回空译文或额度受限时抛出统一在线翻译异常。"""
    _patch_json(monkeypatch, lambda url: (_ for _ in ()).throw(OnlineTranslateError("模拟网络故障")))
    with pytest.raises(OnlineTranslateError, match="在线翻译暂不可用"):
        OnlineTranslator().translate("Reading makes people wise.")

    _patch_json(monkeypatch, lambda url: {"responseData": {"translatedText": "MYMEMORY WARNING: quota exceeded"}})
    with pytest.raises(OnlineTranslateError, match="在线翻译暂不可用"):
        OnlineTranslator().translate("Reading makes people wise.")


def test_online_translator_sentences_and_cancel(monkeypatch):
    """在线翻译按句拆分请求，非英文原样返回，取消事件置位时抛出 TranslationCancelled。"""
    calls = _patch_json(monkeypatch, lambda url: {"responseData": {"translatedText": "译文"}})
    translator = OnlineTranslator()
    result = translator.translate("Reading makes people wise. Practice makes perfect.")
    assert result == "译文译文"
    assert len(calls) == 2
    assert translator.translate("中文内容") == "中文内容"
    assert translator.translate("   ") == ""

    event = threading.Event()
    event.set()
    with pytest.raises(TranslationCancelled):
        translator.translate("Reading makes people wise.", cancel_event=event)


def test_translation_mode_normalize_and_set_mode():
    """翻译方式规范化与运行时切换通道列表。"""
    assert normalize_translation_mode("online") == "online"
    assert normalize_translation_mode(" ONLINE ") == "online"
    assert normalize_translation_mode("offline") == "offline"
    assert normalize_translation_mode("unknown") == "offline"
    assert normalize_translation_mode(None) == "offline"

    service = TranslationService(cache=None, mode="offline")
    assert service.mode == "offline"
    assert [type(p) for p in service.providers] == [OfflineProvider]
    service.set_mode("online")
    assert service.mode == "online"
    assert [type(p) for p in service.providers] == [OnlineProvider, OfflineProvider]
    service.set_mode("offline")
    assert service.mode == "offline"
    assert [type(p) for p in service.providers] == [OfflineProvider]
    service.close()


def test_online_mode_uses_online_then_falls_back_offline(monkeypatch):
    """在线模式优先调用在线接口，在线失败时自动回退到离线翻译。"""
    service = TranslationService(cache=None, mode="online")
    assert [type(p) for p in service.providers] == [OnlineProvider, OfflineProvider]
    try:
        _patch_json(monkeypatch, lambda url: {"responseData": {"translatedText": "读书使人明智。"}})
        online_result = service.translate("Reading makes people wise.")
        assert online_result.provider == "在线翻译"
        assert online_result.text == "读书使人明智。"
        assert online_result.cached is False

        _patch_json(monkeypatch, lambda url: (_ for _ in ()).throw(OnlineTranslateError("模拟离线网络")))
        offline_result = service.translate("Practice makes perfect.")
        assert offline_result.provider == "离线翻译"
        assert CJK_RE.search(offline_result.text)
        assert service.last_provider_errors == []
    finally:
        service.close()


def test_online_provider_missing_result_raises_translation_error(monkeypatch):
    """在线接口返回空译文时，在线通道转换为 TranslationError 供服务层回退。"""
    _patch_json(monkeypatch, lambda url: {"responseData": {"translatedText": ""}})
    provider = OnlineProvider(OnlineTranslator(timeout=0.5))
    with pytest.raises(TranslationError, match="在线翻译暂不可用"):
        provider.translate_chunk("Reading makes people wise.")

    service = TranslationService(cache=None, providers=[provider])
    _patch_json(monkeypatch, lambda url: {"responseData": {"translatedText": ""}})
    with pytest.raises(TranslationError):
        service.translate("Reading makes people wise.")
