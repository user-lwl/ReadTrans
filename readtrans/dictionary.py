# -*- coding: utf-8 -*-
"""
词典查询服务（完全离线）。

使用随程序打包的 ECDICT 离线词典（SQLite，约 6 万常用词与考试词汇），
支持大小写不敏感、所有格与常见词形还原，查询过程不依赖任何网络服务。
作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import re
import sqlite3
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .textutil import normalize_apostrophes

# ECDICT 考试标签中文名
TAG_LABELS = {
    "zk": "中考",
    "gk": "高考",
    "cet4": "四级",
    "cet6": "六级",
    "ky": "考研",
    "toefl": "托福",
    "ielts": "雅思",
    "gre": "GRE",
}

# 词性缩写对应的展示名称
POS_NAMES = {
    "n": "名词",
    "v": "动词",
    "vt": "及物动词",
    "vi": "不及物动词",
    "adj": "形容词",
    "adv": "副词",
    "prep": "介词",
    "conj": "连词",
    "pron": "代词",
    "num": "数词",
    "art": "冠词",
    "int": "感叹词",
    "aux": "助动词",
    "abbr": "缩写",
    "phr": "短语",
}

@dataclass
class DictionaryResult:
    """词典查询结果。"""

    word: str
    phonetic: str = ""
    translation: str = ""
    definition: str = ""
    pos: str = ""
    tag: str = ""
    exchange: str = ""
    source: str = "local"          # local / online
    base_word: str = ""            # 词形还原后的原形（若与查询词不同）
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def phonetic_display(self) -> str:
        """
        生成带斜杠的音标展示文本。

        @return 如 /ˈæpl/ 的音标；无音标时返回空字符串
        @author user-lwl
        @date 2026-12-17
        """
        phonetic = (self.phonetic or "").strip()
        if not phonetic:
            return ""
        if phonetic.startswith("/") or phonetic.startswith("["):
            return phonetic
        return f"/{phonetic}/"

    def senses(self) -> list[tuple[str, str]]:
        """
        将中文释义按行拆分为 (词性/标签, 释义) 列表。

        @return 释义行列表
        @author user-lwl
        @date 2026-12-17
        """
        rows: list[tuple[str, str]] = []
        for raw_line in (self.translation or "").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            # 形如 "n. 苹果" / "vt. 放弃, 抛弃" / "adj. 较好的"
            match = re.match(r"^([a-zA-Z]{1,5})\.\s*(.+)$", line)
            if match:
                rows.append((match.group(1).lower() + ".", match.group(2).strip()))
                continue
            # 形如 "[网络] 胡德；兜帽" / "[医] 苹果"
            match = re.match(r"^\[([^\]]+)\]\s*(.+)$", line)
            if match:
                rows.append((f"[{match.group(1)}]", match.group(2).strip()))
                continue
            rows.append(("", line))
        return rows

    def tag_labels(self) -> list[str]:
        """
        将 ECDICT 考试标签转换为中文标签列表。

        @return 标签列表（如 ["考研", "六级"]）
        @author user-lwl
        @date 2026-12-17
        """
        labels: list[str] = []
        for token in (self.tag or "").split():
            label = TAG_LABELS.get(token.lower())
            if label and label not in labels:
                labels.append(label)
        return labels

    def brief_meaning(self, limit: int = 80) -> str:
        """
        生成一行简要释义，用于生词本列表与提示。

        @param limit 最大字符数
        @return 简要释义
        @author user-lwl
        @date 2026-12-17
        """
        senses = self.senses()
        text = ""
        for pos, content in senses:
            if pos.startswith("[网络]") or pos.startswith("[医]"):
                continue
            text = f"{pos} {content}".strip() if pos else content
            break
        if not text and senses:
            pos, content = senses[0]
            text = f"{pos} {content}".strip() if pos else content
        text = re.sub(r"\s+", " ", text)
        return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


class OfflineDictionary:
    """离线 ECDICT 词典（SQLite）。"""

    def __init__(self, db_path: str | Path):
        """
        打开只读词典数据库。

        @param db_path dict.db 路径
        @author user-lwl
        @date 2026-12-17
        """
        self.db_path = Path(db_path)
        self.available = self.db_path.exists()
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None
        if self.available:
            try:
                self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
                self._conn.row_factory = sqlite3.Row
                self._conn.execute("PRAGMA query_only=ON")
            except Exception:
                self.available = False
                self._conn = None

    def close(self) -> None:
        """
        关闭数据库连接。

        @author user-lwl
        @date 2026-12-17
        """
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None

    def stats(self) -> dict[str, str]:
        """
        读取词典元信息（词条数、词形数、来源）。

        @return 元信息字典
        @author user-lwl
        @date 2026-12-17
        """
        if not self._conn:
            return {}
        with self._lock:
            try:
                rows = self._conn.execute("SELECT key, value FROM meta").fetchall()
                return {str(row["key"]): str(row["value"]) for row in rows}
            except Exception:
                return {}

    def _fetch_entry(self, key: str) -> sqlite3.Row | None:
        """按小写键读取词条。"""
        if not self._conn:
            return None
        row = self._conn.execute("SELECT * FROM entries WHERE key = ?", (key,)).fetchone()
        return row

    def _fetch_forms(self, form: str) -> list[sqlite3.Row]:
        """按变形词读取对应词元词条。"""
        if not self._conn:
            return []
        rows = self._conn.execute(
            "SELECT e.* FROM forms f JOIN entries e ON e.key = f.base_key WHERE f.form = ? LIMIT 3",
            (form,),
        ).fetchall()
        return list(rows)

    @staticmethod
    def _clean_query(raw: str) -> str:
        """
        清理查询词：统一撇号、去首尾标点与多余空白。

        @param raw 原始输入
        @return 清理后的查询词
        @author user-lwl
        @date 2026-12-17
        """
        text = normalize_apostrophes(raw or "").strip()
        text = re.sub(r"\s+", " ", text)
        text = text.strip("\"'“”‘’()[]{}<>.,;:!?，。；：！？")
        return text

    @staticmethod
    def _base_candidates(lower: str) -> list[str]:
        """
        生成所有格、复数与常见派生词的候选原形。

        @param lower 小写查询词
        @return 候选原形列表（按优先级排序）
        @author user-lwl
        @date 2026-12-17
        """
        candidates: list[str] = []
        if not lower:
            return candidates

        def add(value: str) -> None:
            if value and value not in candidates and len(value) >= 2:
                candidates.append(value)

        # 所有格：America's -> america；students' -> students
        if lower.endswith("'s"):
            add(lower[:-2])
        if lower.endswith("s'"):
            add(lower[:-2])
        if lower.endswith("'"):
            add(lower[:-1])

        # 规则屈折变化（仅在变形表未命中时使用）
        if lower.endswith("ies") and len(lower) > 4:
            add(lower[:-3] + "y")
        if lower.endswith("ied") and len(lower) > 4:
            add(lower[:-3] + "y")
        if lower.endswith("es") and len(lower) > 3:
            add(lower[:-2])
        if lower.endswith("s") and not lower.endswith("ss") and len(lower) > 2:
            add(lower[:-1])
        if lower.endswith("ed") and len(lower) > 3:
            add(lower[:-2])
            add(lower[:-1])
            if len(lower) > 4 and lower[-3] == lower[-4]:
                add(lower[:-3])
        if lower.endswith("ing") and len(lower) > 4:
            add(lower[:-3])
            add(lower[:-3] + "e")
            if len(lower) > 5 and lower[-4] == lower[-5]:
                add(lower[:-4])
        if lower.endswith("er") and len(lower) > 3:
            add(lower[:-2])
            add(lower[:-1])
        if lower.endswith("est") and len(lower) > 4:
            add(lower[:-3])
            add(lower[:-2])
        if lower.endswith("ly") and len(lower) > 4:
            add(lower[:-2])
        return candidates

    def lookup(self, raw: str) -> DictionaryResult | None:
        """
        查询离线词典。

        依次尝试：直接命中 -> 所有格/词形表 -> 规则词形还原。

        @param raw 查询词
        @return 查询结果，未收录时返回 None
        @author user-lwl
        @date 2026-12-17
        """
        display = self._clean_query(raw)
        if not display or " " in display or not self.available:
            return None
        lower = display.lower()
        with self._lock:
            if not self._conn:
                return None
            try:
                direct = self._fetch_entry(lower)
                if direct is not None:
                    return self._row_to_result(direct, display, base_word="")
                for cand in self._base_candidates(lower):
                    # 优先在 entries 中找派生原形，再查 forms 词形映射
                    row = self._fetch_entry(cand)
                    if row is not None:
                        return self._row_to_result(row, display, base_word=str(row["word"]))
                    form_rows = self._fetch_forms(cand)
                    if form_rows:
                        row = form_rows[0]
                        return self._row_to_result(row, display, base_word=str(row["word"]))
                    form_rows = self._fetch_forms(lower)
                    if form_rows:
                        row = form_rows[0]
                        return self._row_to_result(row, display, base_word=str(row["word"]))
                # 最后尝试直接以 whole 作为 form（如不规则变化 went -> go）
                form_rows = self._fetch_forms(lower)
                if form_rows:
                    row = form_rows[0]
                    return self._row_to_result(row, display, base_word=str(row["word"]))
            except sqlite3.Error:
                return None
        return None

    @staticmethod
    def _row_to_result(row: sqlite3.Row, query_display: str, base_word: str) -> DictionaryResult:
        """
        将数据库行转换为查询结果。

        @param row 数据库行
        @param query_display 用户查询词（保留大小写）
        @param base_word 还原后的原形（无还原时为空）
        @return DictionaryResult
        @author user-lwl
        @date 2026-12-17
        """
        key = str(row["key"])
        stored_word = str(row["word"] or key)
        # 若用户查询词与词条仅大小写不同，展示用户选中的词形（如 China、AI）
        display_word = query_display if query_display.lower() == key else stored_word
        resolved_base = ""
        if base_word and base_word.lower() != query_display.lower():
            resolved_base = base_word
        return DictionaryResult(
            word=display_word,
            phonetic=str(row["phonetic"] or ""),
            translation=str(row["translation"] or ""),
            definition=str(row["definition"] or ""),
            pos=str(row["pos"] or ""),
            tag=str(row["tag"] or ""),
            exchange=str(row["exchange"] or ""),
            source="local",
            base_word=resolved_base,
        )


class DictionaryService:
    """离线词典服务。"""

    def __init__(self, db_path: str | Path):
        """
        初始化离线词典。

        @param db_path dict.db 路径
        @author user-lwl
        @date 2026-12-17
        """
        self.offline = OfflineDictionary(db_path)

    def lookup_local(self, word: str) -> DictionaryResult | None:
        """
        使用离线词典查询单词。

        @param word 查询词
        @return 查询结果或 None
        @author user-lwl
        @date 2026-12-17
        """
        return self.offline.lookup(word)

    def close(self) -> None:
        """
        释放数据库资源。

        @author user-lwl
        @date 2026-12-17
        """
        self.offline.close()
