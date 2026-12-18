# -*- coding: utf-8 -*-
"""
英译中翻译服务（支持离线与在线两种模式）。

默认使用随程序打包的离线神经翻译引擎（OPUS-MT en-zh ONNX 量化模型），
在本地 CPU 完成短语、句子、段落与全文翻译，全程不发起网络请求；
用户也可在设置中切换为“在线翻译”，优先联网调用在线翻译接口，
网络不可用时自动回退到离线引擎。支持长文本自动分块、译文缓存与任务取消，
并可在后台线程中安全调用。

作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any

from .offline_translator import OfflineTranslateError, OfflineTranslator, preload_runtime
from .online_translator import OnlineTranslateError, OnlineTranslator
from .storage import CacheStore
from .textutil import split_chunks

# 翻译方式配置值
TRANSLATION_MODE_OFFLINE = "offline"
TRANSLATION_MODE_ONLINE = "online"
DEFAULT_TRANSLATION_MODE = TRANSLATION_MODE_OFFLINE

# 翻译失败时给用户看的统一提示
TRANSLATION_UNAVAILABLE_MESSAGE = "翻译服务暂时不可用，请稍后重试或在设置中切换翻译方式。"


def normalize_translation_mode(value: Any) -> str:
    """
    规范化翻译方式配置值。

    @param value 配置值（offline / online 或其他）
    @return 规范化后的配置值，非法值回退为 offline
    @author user-lwl
    @date 2026-12-17
    """
    return TRANSLATION_MODE_ONLINE if str(value or "").strip().lower() == TRANSLATION_MODE_ONLINE else TRANSLATION_MODE_OFFLINE


class TranslationError(Exception):
    """翻译失败时抛出的用户可读异常。"""


class TranslationCancelled(Exception):
    """翻译任务被取消。"""


@dataclass
class TranslationResult:
    """单次翻译结果。"""

    text: str
    provider: str
    cached: bool = False


class BaseProvider:
    """翻译通道基类。"""

    name = "base"
    label = "基础通道"
    max_chunk = 1500
    join_with = ""

    def translate_chunk(self, text: str) -> str:  # pragma: no cover - 抽象方法
        """
        翻译单个文本块。

        @param text 原文块（长度不超过 max_chunk）
        @return 译文
        @author user-lwl
        @date 2026-12-17
        """
        raise NotImplementedError

    def translate(self, text: str, cancel_event: Any = None) -> str:
        """
        翻译任意长度文本：按块切分并拼接译文。

        @param text 原文
        @param cancel_event 可选取消事件（threading.Event），置位后抛出 TranslationCancelled
        @return 译文
        @raises TranslationError 任一子块翻译失败时抛出
        @author user-lwl
        @date 2026-12-17
        """
        chunks = split_chunks(text, self.max_chunk)
        outputs: list[str] = []
        for chunk in chunks:
            if cancel_event is not None and cancel_event.is_set():
                raise TranslationCancelled()
            result = self.translate_chunk(chunk).strip()
            if result:
                outputs.append(result)
        return self.join_with.join(outputs).strip()

    def close(self) -> None:
        """
        释放通道占用的资源（默认无操作）。

        @author user-lwl
        @date 2026-12-17
        """
        return None


class OfflineProvider(BaseProvider):
    """本地离线神经翻译通道（OPUS-MT en-zh ONNX 模型）。"""

    name = "offline"
    label = "离线翻译"
    max_chunk = 20000
    join_with = ""

    def __init__(self, translator: OfflineTranslator | None = None):
        """
        初始化离线翻译通道。

        @param translator 可选离线翻译引擎实例（默认使用随程序打包的模型）
        @author user-lwl
        @date 2026-12-17
        """
        self._translator = translator
        self._lock = threading.Lock()
        # 主线程提前导入本地推理依赖，避免在后台工作线程首次导入时崩溃
        preload_runtime()

    @property
    def translator(self) -> OfflineTranslator:
        """延迟创建离线翻译引擎实例。"""
        with self._lock:
            if self._translator is None:
                self._translator = OfflineTranslator()
            return self._translator

    def translate_chunk(self, text: str) -> str:
        """
        翻译单个文本块（自动分句与标点整理）。

        @param text 原文
        @return 译文
        @raises TranslationError 模型缺失或推理失败时抛出
        @author user-lwl
        @date 2026-12-17
        """
        try:
            return self.translator.translate(text)
        except OfflineTranslateError as exc:
            raise TranslationError(str(exc)) from exc

    def translate(self, text: str, cancel_event: Any = None) -> str:
        """
        翻译任意长度文本，支持任务取消。

        @param text 原文
        @param cancel_event 取消事件
        @return 译文
        @raises TranslationCancelled 任务被取消时抛出
        @raises TranslationError 模型缺失或推理失败时抛出
        @author user-lwl
        @date 2026-12-17
        """
        try:
            return self.translator.translate(text, cancel_event=cancel_event)
        except TranslationCancelled:
            raise
        except OfflineTranslateError as exc:
            raise TranslationError(str(exc)) from exc

    def close(self) -> None:
        """释放离线模型占用的内存。"""
        with self._lock:
            if self._translator is not None:
                self._translator.close()


class OnlineProvider(BaseProvider):
    """在线翻译通道（MyMemory 公共接口，需要网络连接）。"""

    name = "online"
    label = "在线翻译"
    max_chunk = 20000
    join_with = ""

    def __init__(self, translator: OnlineTranslator | None = None):
        """
        初始化在线翻译通道。

        @param translator 可选在线翻译引擎实例
        @author user-lwl
        @date 2026-12-17
        """
        self._translator = translator or OnlineTranslator()

    def translate_chunk(self, text: str) -> str:
        """
        翻译单个文本块。

        @param text 原文
        @return 译文
        @raises TranslationError 在线接口失败时抛出
        @author user-lwl
        @date 2026-12-17
        """
        try:
            return self._translator.translate(text)
        except OnlineTranslateError as exc:
            raise TranslationError(str(exc)) from exc

    def translate(self, text: str, cancel_event: Any = None) -> str:
        """
        翻译任意长度文本，支持任务取消。

        @param text 原文
        @param cancel_event 取消事件
        @return 译文
        @raises TranslationCancelled 任务被取消时抛出
        @raises TranslationError 在线接口失败时抛出
        @author user-lwl
        @date 2026-12-17
        """
        try:
            return self._translator.translate(text, cancel_event=cancel_event)
        except TranslationCancelled:
            raise
        except OnlineTranslateError as exc:
            raise TranslationError(str(exc)) from exc


def build_providers(mode: str) -> list[BaseProvider]:
    """
    根据翻译方式创建翻译通道列表。

    @param mode 翻译方式（offline / online）
    @return 翻译通道列表；在线模式为在线优先、离线兜底
    @author user-lwl
    @date 2026-12-17
    """
    if normalize_translation_mode(mode) == TRANSLATION_MODE_ONLINE:
        return [OnlineProvider(), OfflineProvider()]
    return [OfflineProvider()]


class TranslationService:
    """翻译服务：缓存 + 通道管理（支持离线 / 在线两种模式）。"""

    def __init__(
        self,
        cache: CacheStore | None = None,
        providers: list[BaseProvider] | None = None,
        mode: str = DEFAULT_TRANSLATION_MODE,
    ):
        """
        初始化翻译服务。

        @param cache 翻译缓存（可为 None，用于测试）
        @param providers 自定义通道列表（默认根据翻译方式自动创建）
        @param mode 翻译方式：offline（默认，仅离线）或 online（在线优先，失败回退离线）
        @author user-lwl
        @date 2026-12-17
        """
        self.cache = cache
        self.mode = normalize_translation_mode(mode)
        self.providers: list[BaseProvider] = providers if providers is not None else build_providers(self.mode)
        self.last_provider_errors: list[str] = []
        # 串行化推理调用，避免标题翻译与段落翻译并发访问同一离线模型实例
        self._translate_lock = threading.Lock()

    def set_mode(self, mode: str) -> None:
        """
        切换翻译方式并重建翻译通道。

        @param mode 翻译方式（offline / online）
        @author user-lwl
        @date 2026-12-17
        """
        normalized = normalize_translation_mode(mode)
        if normalized == self.mode:
            return
        old_providers = self.providers
        self.mode = normalized
        self.providers = build_providers(normalized)
        for provider in old_providers:
            try:
                provider.close()
            except Exception:
                pass

    def translate(self, text: str, cancel_event: Any = None) -> TranslationResult:
        """
        翻译一段英文为中文（命中缓存时直接返回）。

        @param text 原文（句子、短语或段落）
        @param cancel_event 可选取消事件
        @return TranslationResult 译文与来源通道
        @raises TranslationCancelled 任务被取消时抛出
        @raises TranslationError 全部通道均失败时抛出
        @author user-lwl
        @date 2026-12-17
        """
        source = " ".join((text or "").split())
        if not source:
            return TranslationResult(text="", provider="")
        if not any(ch.isalpha() and ord(ch) < 128 for ch in source):
            return TranslationResult(text=source, provider="原文")
        # 先查缓存（缓存键按原文空白规范化计算）
        if self.cache is not None:
            cached = self.cache.get(source)
            if cached and cached.get("dst"):
                return TranslationResult(text=str(cached["dst"]), provider=str(cached.get("provider") or "缓存"), cached=True)
        # 依次尝试各通道（加锁保证同一时刻只有一个推理任务占用翻译引擎）
        errors: list[str] = []
        with self._translate_lock:
            for provider in self.providers:
                try:
                    result = provider.translate(source, cancel_event=cancel_event)
                    if result:
                        if self.cache is not None:
                            self.cache.set(source, result, provider.label)
                        self.last_provider_errors = []
                        return TranslationResult(text=result, provider=provider.label, cached=False)
                except TranslationCancelled:
                    raise
                except Exception as exc:
                    errors.append(str(exc) or TRANSLATION_UNAVAILABLE_MESSAGE)
                    continue
        self.last_provider_errors = errors
        message = errors[0] if errors else TRANSLATION_UNAVAILABLE_MESSAGE
        raise TranslationError(message or TRANSLATION_UNAVAILABLE_MESSAGE)

    def close(self) -> None:
        """
        释放全部翻译通道资源。

        @author user-lwl
        @date 2026-12-17
        """
        for provider in self.providers:
            try:
                provider.close()
            except Exception:
                pass
