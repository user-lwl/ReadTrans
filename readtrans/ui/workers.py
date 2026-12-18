# -*- coding: utf-8 -*-
"""
后台任务（线程池 Worker）。

将离线翻译、全文逐段翻译与文件导入放到 QThreadPool 中执行，
通过 Qt 信号把结果切回主线程更新界面，避免界面卡顿。
词典查询直接读取本地 SQLite，耗时极短，无需后台线程。
作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import threading
from typing import Any

from PyQt5.QtCore import QObject, QRunnable, pyqtSignal

from ..importers import ArticleImportError, ParsedDocument, parse_file
from ..translator import (
    TranslationCancelled,
    TranslationError,
    TranslationService,
)


class TranslateSignals(QObject):
    """句子/段落翻译信号。"""

    done = pyqtSignal(str, str, bool, str)  # 译文, 通道名, 是否命中缓存, 错误信息
    finished = pyqtSignal()


class TranslateWorker(QRunnable):
    """单段文本翻译任务。"""

    def __init__(self, service: TranslationService, text: str, cancel_event: threading.Event | None = None):
        """
        初始化翻译任务。

        @param service 翻译服务
        @param text 原文
        @param cancel_event 可选取消事件
        @author user-lwl
        @date 2026-12-17
        """
        super().__init__()
        self.service = service
        self.text = text
        self.cancel_event = cancel_event
        self.signals = TranslateSignals()

    def run(self) -> None:
        """
        执行翻译并发出结果信号。

        @author user-lwl
        @date 2026-12-17
        """
        try:
            result = self.service.translate(self.text, cancel_event=self.cancel_event)
            self.signals.done.emit(result.text, result.provider, result.cached, "")
        except TranslationCancelled:
            self.signals.done.emit("", "", False, "翻译已取消")
        except TranslationError as exc:
            self.signals.done.emit("", "", False, str(exc))
        except Exception:
            self.signals.done.emit("", "", False, "翻译失败，请稍后重试")
        finally:
            self.signals.finished.emit()


class FullTranslationSignals(QObject):
    """全文翻译信号。"""

    paragraph = pyqtSignal(int, int, int, str, str)  # 段落索引, 已完成数, 总数, 译文, 通道
    failed = pyqtSignal(str, int, int, int)          # 错误信息, 段落索引, 已完成数, 总数
    finished = pyqtSignal()
    cancelled = pyqtSignal()


class FullTranslationWorker(QRunnable):
    """全文逐段翻译任务（支持取消）。"""

    def __init__(self, service: TranslationService, items: list[tuple[int, str]], cancel_event: threading.Event):
        """
        初始化全文翻译任务。

        @param service 翻译服务
        @param items 待翻译列表 [(段落索引, 英文原文), ...]
        @param cancel_event 取消事件
        @author user-lwl
        @date 2026-12-17
        """
        super().__init__()
        self.service = service
        self.items = items
        self.cancel_event = cancel_event
        self.signals = FullTranslationSignals()

    def run(self) -> None:
        """
        逐段翻译并实时发出每段结果。

        @author user-lwl
        @date 2026-12-17
        """
        total = len(self.items)
        done = 0
        try:
            for index, text in self.items:
                if self.cancel_event.is_set():
                    self.signals.cancelled.emit()
                    return
                try:
                    result = self.service.translate(text, cancel_event=self.cancel_event)
                except TranslationCancelled:
                    self.signals.cancelled.emit()
                    return
                except TranslationError as exc:
                    self.signals.failed.emit(str(exc), index, done, total)
                    return
                except Exception:
                    self.signals.failed.emit("翻译失败，请稍后重试", index, done, total)
                    return
                done += 1
                if self.cancel_event.is_set():
                    self.signals.cancelled.emit()
                    return
                self.signals.paragraph.emit(index, done, total, result.text, result.provider)
        finally:
            self.signals.finished.emit()


class ImportSignals(QObject):
    """文章导入信号。"""

    file_done = pyqtSignal(int, str, object, str)  # 序号, 路径, ParsedDocument | None, 错误信息
    finished = pyqtSignal(list)


class ImportWorker(QRunnable):
    """批量解析导入文件任务。"""

    def __init__(self, paths: list[str]):
        """
        初始化导入任务。

        @param paths 文件路径列表
        @author user-lwl
        @date 2026-12-17
        """
        super().__init__()
        self.paths = list(paths)
        self.signals = ImportSignals()

    def run(self) -> None:
        """
        逐个解析文件并发出结果。

        @author user-lwl
        @date 2026-12-17
        """
        results: list[dict[str, Any]] = []
        for index, path in enumerate(self.paths):
            if self._is_cancelled():
                break
            try:
                doc = parse_file(path)
                results.append({"path": path, "doc": doc, "error": ""})
                self.signals.file_done.emit(index, path, doc, "")
            except ArticleImportError as exc:
                results.append({"path": path, "doc": None, "error": str(exc)})
                self.signals.file_done.emit(index, path, None, str(exc))
            except Exception as exc:  # 防御未知异常导致线程退出
                message = f"解析失败：{exc}"
                results.append({"path": path, "doc": None, "error": message})
                self.signals.file_done.emit(index, path, None, message)
        self.signals.finished.emit(results)

    def _is_cancelled(self) -> bool:
        """
        预留取消扩展点（当前不支持中途取消解析）。

        @return False
        @author user-lwl
        @date 2026-12-17
        """
        return False
