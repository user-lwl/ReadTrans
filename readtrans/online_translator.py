# -*- coding: utf-8 -*-
"""
在线英中翻译引擎（可选通道，需要网络连接）。

使用 MyMemory 公共翻译接口（api.mymemory.translated.net）完成整句翻译，
支持按句切分、任务取消与中文标点整理。
仅在用户于设置中主动选择“在线翻译”时启用，离线模式下不会调用本模块。

作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import html
import json
import re
import urllib.parse
import urllib.request
from typing import Any

from . import __app_name__, __version__
from .offline_translator import polish_chinese, split_for_translation

# 在线接口地址（MyMemory 公开 API）
MYMEMORY_URL = "https://api.mymemory.translated.net/get"

# 网络请求超时时间（秒）与请求标识
HTTP_TIMEOUT = 8.0
USER_AGENT = f"{__app_name__}/{__version__}"

# 单块最大字符数（控制在线接口的文本长度限制）
MAX_ONLINE_CHUNK_CHARS = 320


class OnlineTranslateError(Exception):
    """在线翻译失败时抛出的用户可读异常。"""


def _request_json(url: str, timeout: float = HTTP_TIMEOUT) -> Any:
    """
    发起 GET 请求并解析 JSON 响应。

    @param url 请求地址
    @param timeout 超时秒数
    @return 解析后的 JSON 对象
    @raises OnlineTranslateError 网络异常、响应非 JSON 或状态异常时抛出
    @author user-lwl
    @date 2026-12-17
    """
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/plain, */*"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", "replace")
    except Exception as exc:
        raise OnlineTranslateError(f"网络请求失败：{exc}") from exc
    try:
        return json.loads(raw)
    except Exception as exc:
        raise OnlineTranslateError("在线翻译接口返回了无法解析的数据") from exc


def translate_by_mymemory(text: str, timeout: float = HTTP_TIMEOUT) -> str:
    """
    使用 MyMemory 公共接口翻译单块英文。

    @param text 英文文本
    @param timeout 网络请求超时秒数
    @return 中文译文
    @raises OnlineTranslateError 接口失败、额度用尽或未返回译文时抛出
    @author user-lwl
    @date 2026-12-17
    """
    query = urllib.parse.urlencode({"q": text, "langpair": "en|zh-CN"})
    data = _request_json(f"{MYMEMORY_URL}?{query}", timeout)
    response_data = data.get("responseData") if isinstance(data, dict) else None
    translated = ""
    if isinstance(response_data, dict):
        translated = html.unescape(str(response_data.get("translatedText") or "")).strip()
    if not translated:
        raise OnlineTranslateError("MyMemory 未返回译文")
    if translated.upper().startswith("MYMEMORY WARNING") or translated.lower() == text.strip().lower():
        raise OnlineTranslateError("MyMemory 翻译额度受限或未返回有效译文")
    return translated


class OnlineTranslator:
    """在线英中翻译引擎（MyMemory 公共接口）。"""

    def __init__(self, timeout: float = HTTP_TIMEOUT):
        """
        初始化在线翻译引擎。

        @param timeout 单次网络请求超时秒数
        @author user-lwl
        @date 2026-12-17
        """
        self.timeout = float(timeout)

    def translate_chunk(self, chunk: str) -> str:
        """
        翻译单个文本块（调用 MyMemory 在线接口）。

        @param chunk 英文文本块
        @return 中文译文
        @raises OnlineTranslateError 在线接口失败时抛出
        @author user-lwl
        @date 2026-12-17
        """
        source = " ".join((chunk or "").split())
        if not source:
            return ""
        try:
            result = translate_by_mymemory(source, self.timeout)
            if result:
                return result
        except Exception as exc:
            raise OnlineTranslateError("在线翻译暂不可用，请检查网络连接，或切换为离线翻译。") from exc
        raise OnlineTranslateError("在线翻译暂不可用，请检查网络连接，或切换为离线翻译。")

    def translate(self, text: str, cancel_event: Any = None) -> str:
        """
        翻译英文文本：自动分句，逐句调用在线接口后拼接为中文。

        @param text 英文原文（短语、句子或段落）
        @param cancel_event 可选取消事件（threading.Event），置位后在句间抛出 TranslationCancelled
        @return 中文译文（非英文文本原样返回）
        @raises TranslationCancelled 任务被取消时抛出
        @raises OnlineTranslateError 在线接口全部失败时抛出
        @author user-lwl
        @date 2026-12-17
        """
        source = " ".join((text or "").replace("\u00a0", " ").split())
        if not source:
            return ""
        if not re.search(r"[A-Za-z]", source):
            return source
        chunks = split_for_translation(source, max_chars=MAX_ONLINE_CHUNK_CHARS)
        outputs: list[str] = []
        for chunk in chunks:
            if cancel_event is not None and cancel_event.is_set():
                from .translator import TranslationCancelled

                raise TranslationCancelled()
            translated = self.translate_chunk(chunk)
            if translated:
                outputs.append(translated)
        return polish_chinese("".join(outputs))
