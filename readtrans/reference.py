# -*- coding: utf-8 -*-
"""
内置真题参考译文匹配。

内置的 2010-2026 年真题自带逐句/逐段参考译文。当用户划选句子或整段时，
优先匹配内置译文，无需联网即可即时显示；未匹配到再调用离线翻译引擎。

作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import re

from .models import Article
from .textutil import normalize_for_match


class ReferenceIndex:
    """单篇文章的参考译文索引。"""

    def __init__(self, article: Article):
        """
        构建句子与段落级译文索引。

        @param article 文章对象
        @author user-lwl
        @date 2026-12-17
        """
        self.article = article
        self._sentence_map: dict[str, str] = {}
        self._sentence_compact: dict[str, str] = {}
        self._paragraph_map: dict[str, str] = {}
        self._paragraph_compact: dict[str, str] = {}
        for sent in article.sentences:
            if sent.zh:
                key = normalize_for_match(sent.text)
                if key:
                    self._sentence_map.setdefault(key, sent.zh)
                    self._sentence_compact.setdefault(re.sub(r"\s+", "", key), sent.zh)
        for para in article.paragraphs:
            if para.zh:
                key = normalize_for_match(para.en)
                if key:
                    self._paragraph_map.setdefault(key, para.zh)
                    self._paragraph_compact.setdefault(re.sub(r"\s+", "", key), para.zh)

    def lookup(self, raw_text: str) -> tuple[str | None, str]:
        """
        查询选区对应的参考译文。

        @param raw_text 用户选中的英文文本
        @return (参考译文或 None, 匹配类型："sentence" / "paragraph" / "")
        @author user-lwl
        @date 2026-12-17
        """
        key = normalize_for_match(raw_text)
        if not key:
            return None, ""
        if key in self._sentence_map:
            return self._sentence_map[key], "sentence"
        if key in self._paragraph_map:
            return self._paragraph_map[key], "paragraph"
        compact = re.sub(r"\s+", "", key)
        if compact in self._sentence_compact:
            return self._sentence_compact[compact], "sentence"
        if compact in self._paragraph_compact:
            return self._paragraph_compact[compact], "paragraph"
        return None, ""

    def paragraph_translations(self) -> list[str | None]:
        """
        返回逐段参考译文列表（缺失段落为 None）。

        @return 段落译文列表
        @author user-lwl
        @date 2026-12-17
        """
        return [p.zh for p in self.article.paragraphs]
