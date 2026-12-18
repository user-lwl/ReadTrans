# -*- coding: utf-8 -*-
"""
文章数据模型。

定义段落、句子与文章结构，内置真题和用户导入文章共用同一模型。
作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .textutil import word_count


@dataclass
class Paragraph:
    """文章段落：英文原文与可选中文译文。"""

    en: str
    zh: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """
        转换为可序列化字典。

        @return 段落字典
        @author user-lwl
        @date 2026-12-17
        """
        return {"en": self.en, "zh": self.zh}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Paragraph":
        """
        从字典构造段落。

        @param data 段落字典
        @return 段落对象
        @author user-lwl
        @date 2026-12-17
        """
        zh = data.get("zh")
        return cls(en=str(data.get("en") or ""), zh=str(zh) if zh else None)


@dataclass
class Sentence:
    """文章句子：用于内置参考译文匹配。"""

    text: str
    zh: str | None = None
    pid: int = 0

    def to_dict(self) -> dict[str, Any]:
        """
        转换为可序列化字典。

        @return 句子字典
        @author user-lwl
        @date 2026-12-17
        """
        return {"text": self.text, "zh": self.zh, "pid": self.pid}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Sentence":
        """
        从字典构造句子。

        @param data 句子字典
        @return 句子对象
        @author user-lwl
        @date 2026-12-17
        """
        zh = data.get("zh")
        return cls(text=str(data.get("text") or ""), zh=str(zh) if zh else None, pid=int(data.get("pid") or 0))


@dataclass
class Article:
    """文章对象：内置真题（只读）或用户导入文章（可编辑）。"""

    id: str
    title: str
    paragraphs: list[Paragraph]
    source: str = "user"
    year: int | None = None
    exam: str = "自导入"
    exam_key: str = "user"
    section: str = "导入文章"
    section_key: str = "user"
    label: str = ""
    title_is_custom: bool = True
    sentences: list[Sentence] = field(default_factory=list)
    has_reference_translation: bool = False
    original_filename: str = ""
    format: str = ""
    created_at: str = ""
    updated_at: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """
        补全词数与时间字段。

        @author user-lwl
        @date 2026-12-17
        """
        if self.source == "builtin":
            # 2010 年前考研英语不分英语（一）/（二），统一显示为“英语”
            if self.exam_key == "old" or "2010" in (self.exam or ""):
                self.exam = "英语"
            # 内置文章若未显式提供参考译文标记，则按段落译文是否齐全推断
            if not self.has_reference_translation:
                self.has_reference_translation = all(bool(p.zh) for p in self.paragraphs) and bool(self.paragraphs)
        else:
            self.source = "user"
            if not self.title_is_custom:
                self.title_is_custom = True

    @property
    def is_builtin(self) -> bool:
        """是否为内置只读文章。"""
        return self.source == "builtin"

    @property
    def is_user(self) -> bool:
        """是否为用户导入文章。"""
        return self.source == "user"

    @property
    def word_count(self) -> int:
        """文章英文单词总数（实时计算）。"""
        return sum(word_count(p.en) for p in self.paragraphs)

    @property
    def body_text(self) -> str:
        """以空行连接各段落的纯文本正文。"""
        return "\n\n".join(p.en for p in self.paragraphs)

    @property
    def location_text(self) -> str:
        """
        生成文章位置描述，如“2020 · 英语（一） · 阅读理解 Part A · Text 1”。

        @return 位置描述文本
        @author user-lwl
        @date 2026-12-17
        """
        parts: list[str] = []
        if self.year:
            parts.append(str(self.year))
        if self.is_builtin:
            parts.append(self.exam)
            parts.append(self.section)
            if self.label:
                parts.append(self.label)
        else:
            parts.append("我的导入")
            parts.append(self.format.upper() if self.format else "文章")
        return " · ".join(p for p in parts if p)

    def display_title(self) -> str:
        """
        获取界面标题：有原文标题时用原标题，否则用位置描述。

        @return 展示标题
        @author user-lwl
        @date 2026-12-17
        """
        if self.title and self.title.strip():
            return self.title.strip()
        return f"{self.location_text} 阅读文章"

    def to_dict(self) -> dict[str, Any]:
        """
        序列化为字典（内置与用户文章使用统一结构）。

        @return 文章字典
        @author user-lwl
        @date 2026-12-17
        """
        data: dict[str, Any] = {
            "id": self.id,
            "source": self.source,
            "year": self.year,
            "exam": self.exam,
            "exam_key": self.exam_key,
            "section": self.section,
            "section_key": self.section_key,
            "label": self.label,
            "title": self.title,
            "title_is_custom": self.title_is_custom,
            "paragraphs": [p.to_dict() for p in self.paragraphs],
            "sentences": [s.to_dict() for s in self.sentences],
            "word_count": self.word_count,
            "has_reference_translation": self.has_reference_translation,
        }
        if self.is_user:
            data.update(
                {
                    "original_filename": self.original_filename,
                    "format": self.format,
                    "created_at": self.created_at,
                    "updated_at": self.updated_at,
                }
            )
        if self.extra:
            data["extra"] = self.extra
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Article":
        """
        从字典构造文章对象。

        @param data 文章字典
        @return 文章对象
        @author user-lwl
        @date 2026-12-17
        """
        paragraphs = [Paragraph.from_dict(p) for p in data.get("paragraphs") or [] if isinstance(p, dict) and p.get("en")]
        sentences = [Sentence.from_dict(s) for s in data.get("sentences") or [] if isinstance(s, dict) and s.get("text")]
        year = data.get("year")
        return cls(
            id=str(data.get("id") or ""),
            title=str(data.get("title") or ""),
            paragraphs=paragraphs,
            source=str(data.get("source") or "user"),
            year=int(year) if year is not None else None,
            exam=str(data.get("exam") or "自导入"),
            exam_key=str(data.get("exam_key") or "user"),
            section=str(data.get("section") or "导入文章"),
            section_key=str(data.get("section_key") or "user"),
            label=str(data.get("label") or ""),
            title_is_custom=bool(data.get("title_is_custom", False)),
            sentences=sentences,
            has_reference_translation=bool(data.get("has_reference_translation", False)),
            original_filename=str(data.get("original_filename") or ""),
            format=str(data.get("format") or ""),
            created_at=str(data.get("created_at") or ""),
            updated_at=str(data.get("updated_at") or ""),
            extra=dict(data.get("extra") or {}),
        )

    @classmethod
    def create_user(
        cls,
        *,
        title: str,
        paragraphs: list[str],
        original_filename: str = "",
        format: str = "",
    ) -> "Article":
        """
        创建用户导入文章。

        @param title 标题
        @param paragraphs 英文段落列表
        @param original_filename 原始文件名
        @param format 文件格式（不含点）
        @return 新文章对象（id 留空，由存储层分配）
        @author user-lwl
        @date 2026-12-17
        """
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        clean_paras = [Paragraph(en=p.strip(), zh=None) for p in paragraphs if p and p.strip()]
        return cls(
            id="",
            title=title.strip(),
            paragraphs=clean_paras,
            source="user",
            exam="我的文章",
            exam_key="user",
            section="导入文章",
            section_key="user",
            label="",
            title_is_custom=True,
            sentences=[],
            has_reference_translation=False,
            original_filename=original_filename,
            format=format.lower().lstrip("."),
            created_at=now,
            updated_at=now,
        )


def normalize_title(title: str, fallback: str = "未命名文章") -> str:
    """
    清理并限制用户文章标题长度。

    @param title 输入标题
    @param fallback 标题为空时的默认值
    @return 清理后的标题
    @author user-lwl
    @date 2026-12-17
    """
    clean = " ".join((title or "").split()).strip()
    if not clean:
        return fallback
    return clean[:120]
