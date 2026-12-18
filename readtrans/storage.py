# -*- coding: utf-8 -*-
"""
本地持久化存储。

管理三类数据：
1. 可选的本地内置文章库（只读资源，不随仓库分发）与用户导入文章库（可增删改）；
2. 应用设置、生词本；
3. 翻译结果缓存。
全部采用 UTF-8 JSON 文件并原子写入，避免异常退出导致文件损坏。

作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import json
import os
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import Article, Paragraph, normalize_title
from .paths import (
    BUILTIN_ARTICLES_RESOURCE,
    DICT_RESOURCE,
    ensure_user_data_dir,
    resource_path,
)
from .textutil import letter_count, make_cache_key

# 默认设置
DEFAULT_SETTINGS: dict[str, Any] = {
    "article_font_size": 21,       # 文章正文字号（逻辑像素，随系统 DPI 缩放）
    "auto_lookup": True,           # 划词后自动查词/翻译
    "last_article_id": "",         # 上次阅读的文章
    "window_width": 0,             # 上次窗口宽度（0 表示自动）
    "window_height": 0,            # 上次窗口高度（0 表示自动）
    "splitter_state": "",          # 主分栏状态（Base64）
    "left_panel_visible": True,    # 左侧文章目录是否可见
    "right_panel_visible": True,   # 右侧精读面板是否可见
    "my_articles_expanded": True,  # 我的文章分组展开状态
    "last_builtin_year": "",       # 上次展开的年份节点
    "last_import_dir": "",         # 上次导入文件所在目录
    "translation_mode": "offline", # 翻译方式：offline（离线，默认）/ online（在线优先）
}

# 字号允许范围
MIN_FONT_SIZE = 16
MAX_FONT_SIZE = 34
# 翻译缓存条数上限
MAX_CACHE_ENTRIES = 3000


def _now_text() -> str:
    """
    获取当前本地时间字符串。

    @return 形如 2026-12-17 15:30:00 的时间文本
    @author user-lwl
    @date 2026-12-17
    """
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def atomic_write_json(path: Path, data: Any) -> None:
    """
    原子写入 JSON 文件（先写临时文件再替换）。

    @param path 目标文件路径
    @param data 可 JSON 序列化对象
    @raises OSError 写入失败时抛出
    @author user-lwl
    @date 2026-12-17
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + ".tmp")
    text = json.dumps(data, ensure_ascii=False, indent=1)
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        try:
            os.fsync(handle.fileno())
        except OSError:
            pass
    os.replace(tmp_path, path)


def read_json_safe(path: Path, default: Any) -> Any:
    """
    读取 JSON 文件，损坏时尝试备份文件并返回默认值。

    @param path 文件路径
    @param default 默认值
    @return 解析结果
    @author user-lwl
    @date 2026-12-17
    """
    if not path.exists():
        return default
    for candidate in (path, path.with_name(path.name + ".bak")):
        try:
            if not candidate.exists():
                continue
            with open(candidate, "r", encoding="utf-8") as handle:
                return json.load(handle)
        except Exception:
            continue
    # 两个文件均损坏：改名保留现场，避免直接覆盖用户数据
    try:
        broken = path.with_name(path.name + ".corrupt")
        os.replace(path, broken)
    except OSError:
        pass
    return default


def backup_file(path: Path) -> None:
    """
    在覆盖写入前创建上一版本备份。

    @param path 原文件路径
    @author user-lwl
    @date 2026-12-17
    """
    if not path.exists():
        return
    try:
        backup = path.with_name(path.name + ".bak")
        backup.write_bytes(path.read_bytes())
    except OSError:
        pass


class SettingsStore:
    """应用设置存储。"""

    def __init__(self, path: Path):
        """
        加载设置并补齐默认值。

        @param path settings.json 路径
        @author user-lwl
        @date 2026-12-17
        """
        self.path = path
        raw = read_json_safe(path, {})
        if not isinstance(raw, dict):
            raw = {}
        self._data: dict[str, Any] = dict(DEFAULT_SETTINGS)
        for key, value in raw.items():
            if key in DEFAULT_SETTINGS:
                self._data[key] = value
        # 校验数值范围
        try:
            size = int(self._data.get("article_font_size", 21))
        except (TypeError, ValueError):
            size = 21
        self._data["article_font_size"] = max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, size))
        for key in ("auto_lookup", "left_panel_visible", "right_panel_visible", "my_articles_expanded"):
            value = self._data.get(key, DEFAULT_SETTINGS[key])
            # 兼容字符串形式的布尔配置，避免 "0"/"false" 被当作 True
            if isinstance(value, str):
                value = value.strip().lower() in ("1", "true", "yes", "on")
            self._data[key] = bool(value)
        # 窗口尺寸等整数字段容错：损坏值回落为 0（由界面按屏幕自动计算尺寸）
        for key in ("window_width", "window_height"):
            try:
                value = int(self._data.get(key, 0) or 0)
            except (TypeError, ValueError):
                value = 0
            self._data[key] = max(0, value)
        mode = str(self._data.get("translation_mode", "offline")).strip().lower()
        self._data["translation_mode"] = "online" if mode == "online" else "offline"

    def get(self, key: str, default: Any = None) -> Any:
        """
        读取设置项。

        @param key 键名
        @param default 默认值
        @return 设置值
        @author user-lwl
        @date 2026-12-17
        """
        return self._data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        """
        设置并立即持久化单个配置项。

        @param key 键名
        @param value 值
        @author user-lwl
        @date 2026-12-17
        """
        if key == "article_font_size":
            value = max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, int(value)))
        elif key == "translation_mode":
            value = "online" if str(value or "").strip().lower() == "online" else "offline"
        self._data[key] = value
        self.save()

    def update(self, **kwargs: Any) -> None:
        """
        批量更新并持久化设置。

        @param kwargs 键值对
        @author user-lwl
        @date 2026-12-17
        """
        for key, value in kwargs.items():
            if key in DEFAULT_SETTINGS:
                self._data[key] = value
        size = max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, int(self._data.get("article_font_size", 21))))
        self._data["article_font_size"] = size
        mode = str(self._data.get("translation_mode", "offline")).strip().lower()
        self._data["translation_mode"] = "online" if mode == "online" else "offline"
        self.save()

    def save(self) -> None:
        """
        保存设置到磁盘。

        @author user-lwl
        @date 2026-12-17
        """
        try:
            atomic_write_json(self.path, self._data)
        except OSError:
            pass

    def as_dict(self) -> dict[str, Any]:
        """
        返回设置副本。

        @return 设置字典副本
        @author user-lwl
        @date 2026-12-17
        """
        return dict(self._data)


class LibraryStore:
    """文章库：可选的内置文章库（只读，本地数据）+ 用户导入文章（可编辑）。"""

    def __init__(self, builtin_path: Path, user_path: Path):
        """
        加载内置文章与用户文章；内置文章库文件不存在时按空文章库处理。

        @param builtin_path 内置文章 JSON 路径（缺失时不报错，可用于仅导入文章的模式）
        @param user_path 用户文章 JSON 路径
        @raises RuntimeError 内置文章库文件存在但损坏时抛出
        @author user-lwl
        @date 2026-12-17
        """
        self.builtin_path = builtin_path
        self.user_path = user_path
        self._lock = threading.RLock()
        self._builtin: list[Article] = []
        self._builtin_map: dict[str, Article] = {}
        self._user: list[Article] = []
        self._user_map: dict[str, Article] = {}
        self.sources: list[dict[str, str]] = []
        self.coverage = ""
        self._load_builtin()
        self._load_user()

    def _load_builtin(self) -> None:
        """
        加载可选的本地文章库并校验数据格式；文件不存在时不报错。

        @raises RuntimeError 文件存在但损坏时抛出
        @author user-lwl
        @date 2026-12-17
        """
        if not self.builtin_path.exists():
            return
        try:
            with open(self.builtin_path, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except Exception as exc:
            raise RuntimeError(f"内置文章库损坏：{exc}") from exc
        articles = payload.get("articles") if isinstance(payload, dict) else None
        if not isinstance(articles, list) or not articles:
            raise RuntimeError("内置文章库为空或格式不正确")
        self.sources = list(payload.get("sources") or [])
        self.coverage = str(payload.get("coverage") or "")
        for item in articles:
            if not isinstance(item, dict):
                continue
            item = dict(item)
            item["source"] = "builtin"
            try:
                article = Article.from_dict(item)
            except Exception:
                continue
            if not article.id or not article.paragraphs:
                continue
            article.source = "builtin"
            self._builtin.append(article)
            self._builtin_map[article.id] = article

    def _load_user(self) -> None:
        """
        加载用户导入文章，自动忽略来源异常的条目。

        @author user-lwl
        @date 2026-12-17
        """
        raw = read_json_safe(self.user_path, {"articles": []})
        items = raw.get("articles") if isinstance(raw, dict) else raw
        if not isinstance(items, list):
            items = []
        for item in items:
            if not isinstance(item, dict):
                continue
            # 用户库中不允许出现内置来源，防止绕过只读限制
            if item.get("source") == "builtin":
                continue
            try:
                article = Article.from_dict(item)
            except Exception:
                continue
            if not article.paragraphs:
                continue
            article.source = "user"
            if not article.id or not article.id.startswith("u-"):
                article.id = self._new_id()
            if article.id in self._user_map or article.id in self._builtin_map:
                article.id = self._new_id()
            if not article.title:
                article.title = "未命名文章"
            self._user.append(article)
            self._user_map[article.id] = article

    @staticmethod
    def _new_id() -> str:
        """
        生成用户文章唯一 ID。

        @return 形如 u-1a2b3c4d5e6f 的 ID
        @author user-lwl
        @date 2026-12-17
        """
        return "u-" + uuid.uuid4().hex[:12]

    def _save_user(self) -> None:
        """
        保存用户文章库（带上一版本备份）。

        @author user-lwl
        @date 2026-12-17
        """
        payload = {"version": 1, "articles": [a.to_dict() for a in self._user]}
        backup_file(self.user_path)
        atomic_write_json(self.user_path, payload)

    @property
    def builtin_articles(self) -> list[Article]:
        """内置文章列表（按年份倒序、英语一/二、Part A/B 排序）。"""
        return list(self._builtin)

    @property
    def user_articles(self) -> list[Article]:
        """用户文章列表（最近更新在前）。"""
        with self._lock:
            return sorted(self._user, key=lambda a: (a.updated_at or "", a.created_at or ""), reverse=True)

    def get(self, article_id: str) -> Article | None:
        """
        按 ID 获取文章，内置文章优先。

        @param article_id 文章 ID
        @return 文章对象或 None
        @author user-lwl
        @date 2026-12-17
        """
        if not article_id:
            return None
        if article_id in self._builtin_map:
            return self._builtin_map[article_id]
        with self._lock:
            return self._user_map.get(article_id)

    def get_builtin(self, article_id: str) -> Article | None:
        """
        获取内置文章。

        @param article_id 文章 ID
        @return 内置文章或 None
        @author user-lwl
        @date 2026-12-17
        """
        return self._builtin_map.get(article_id)

    def add_user_article(self, title: str, paragraphs: list[str], *, original_filename: str = "", format: str = "") -> Article:
        """
        新增用户导入文章。

        @param title 标题
        @param paragraphs 英文段落列表
        @param original_filename 原始文件名
        @param format 文件格式
        @return 新增的文章对象
        @raises ValueError 段落为空时抛出
        @author user-lwl
        @date 2026-12-17
        """
        clean = [p.strip() for p in paragraphs if p and p.strip()]
        if not clean:
            raise ValueError("文章正文不能为空")
        article = Article.create_user(
            title=normalize_title(title),
            paragraphs=clean,
            original_filename=original_filename,
            format=format,
        )
        with self._lock:
            article.id = self._new_id()
            self._user.append(article)
            self._user_map[article.id] = article
            try:
                self._save_user()
            except Exception:
                # 写入失败时回滚内存状态，避免界面显示已添加但磁盘未保存
                self._user_map.pop(article.id, None)
                try:
                    self._user.remove(article)
                except ValueError:
                    pass
                raise
        return article

    def _require_user_article(self, article_id: str) -> Article:
        """
        获取可编辑的用户文章；内置文章一律拒绝。

        @param article_id 文章 ID
        @return 用户文章对象
        @raises PermissionError 文章为内置只读时抛出
        @raises KeyError 文章不存在时抛出
        @author user-lwl
        @date 2026-12-17
        """
        if article_id in self._builtin_map:
            raise PermissionError("内置文章为只读内容，不能修改或删除")
        article = self._user_map.get(article_id)
        if article is None:
            raise KeyError(f"文章不存在：{article_id}")
        return article

    def update_user_article(self, article_id: str, title: str, paragraphs: list[str]) -> Article:
        """
        修改用户文章的标题与正文。

        @param article_id 文章 ID
        @param title 新标题
        @param paragraphs 新段落列表
        @return 更新后的文章对象
        @raises PermissionError 文章为内置只读时抛出
        @raises KeyError 文章不存在时抛出
        @raises ValueError 正文为空时抛出
        @author user-lwl
        @date 2026-12-17
        """
        clean = [p.strip() for p in paragraphs if p and p.strip()]
        if not clean:
            raise ValueError("文章正文不能为空")
        with self._lock:
            article = self._require_user_article(article_id)
            old_state = (
                article.title,
                article.paragraphs,
                article.sentences,
                article.has_reference_translation,
                article.updated_at,
            )
            article.title = normalize_title(title)
            article.paragraphs = [Paragraph(en=p, zh=None) for p in clean]
            article.sentences = []
            article.has_reference_translation = False
            article.updated_at = _now_text()
            try:
                self._save_user()
            except Exception:
                # 写入失败时恢复修改前的内容，避免内存与磁盘不一致
                (
                    article.title,
                    article.paragraphs,
                    article.sentences,
                    article.has_reference_translation,
                    article.updated_at,
                ) = old_state
                raise
            return article

    def rename_user_article(self, article_id: str, title: str) -> Article:
        """
        仅修改用户文章标题。

        @param article_id 文章 ID
        @param title 新标题
        @return 更新后的文章对象
        @author user-lwl
        @date 2026-12-17
        """
        with self._lock:
            article = self._require_user_article(article_id)
            return self.update_user_article(article_id, title, [p.en for p in article.paragraphs])

    def delete_user_article(self, article_id: str) -> None:
        """
        删除用户文章；内置文章不允许删除。

        @param article_id 文章 ID
        @raises PermissionError 文章为内置只读时抛出
        @raises KeyError 文章不存在时抛出
        @author user-lwl
        @date 2026-12-17
        """
        with self._lock:
            article = self._require_user_article(article_id)
            old_user = self._user
            self._user = [a for a in self._user if a.id != article_id]
            self._user_map.pop(article.id, None)
            try:
                self._save_user()
            except Exception:
                # 写入失败时恢复被移除的文章，避免内存与磁盘不一致
                self._user = old_user
                self._user_map[article.id] = article
                raise

    def builtin_years(self) -> list[int]:
        """
        获取内置文章覆盖的年份（降序）。

        @return 年份列表
        @author user-lwl
        @date 2026-12-17
        """
        return sorted({int(a.year) for a in self._builtin if a.year}, reverse=True)


class VocabStore:
    """生词本存储。"""

    def __init__(self, path: Path):
        """
        加载生词本数据。

        @param path vocab.json 路径
        @author user-lwl
        @date 2026-12-17
        """
        self.path = path
        self._lock = threading.RLock()
        raw = read_json_safe(path, {"entries": []})
        items = raw.get("entries") if isinstance(raw, dict) else raw
        self._entries: list[dict[str, Any]] = []
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict) and item.get("word"):
                    self._entries.append(dict(item))

    def entries(self) -> list[dict[str, Any]]:
        """
        获取生词条目（最近添加在前）。

        @return 生词列表副本
        @author user-lwl
        @date 2026-12-17
        """
        with self._lock:
            return [dict(e) for e in sorted(self._entries, key=lambda x: str(x.get("added_at") or ""), reverse=True)]

    def count(self) -> int:
        """
        获取生词数量。

        @return 生词条数
        @author user-lwl
        @date 2026-12-17
        """
        with self._lock:
            return len(self._entries)

    def _find(self, word: str) -> dict[str, Any] | None:
        """按小写词形查找条目。"""
        target = (word or "").strip().lower()
        for entry in self._entries:
            if str(entry.get("word", "")).strip().lower() == target:
                return entry
        return None

    def contains(self, word: str) -> bool:
        """
        判断单词是否已在生词本中。

        @param word 单词
        @return 是否存在
        @author user-lwl
        @date 2026-12-17
        """
        with self._lock:
            return self._find(word) is not None

    def add(
        self,
        word: str,
        phonetic: str = "",
        translation: str = "",
        article_id: str = "",
        article_title: str = "",
        context: str = "",
    ) -> dict[str, Any]:
        """
        添加或更新生词条目。

        @param word 单词
        @param phonetic 音标
        @param translation 中文释义
        @param article_id 来源文章 ID
        @param article_title 来源文章标题
        @param context 上下文（可选）
        @return 保存后的条目
        @raises ValueError 单词为空时抛出
        @author user-lwl
        @date 2026-12-17
        """
        word = (word or "").strip()
        if not word:
            raise ValueError("单词不能为空")
        with self._lock:
            existing = self._find(word)
            now = _now_text()
            if existing is not None:
                existing.update(
                    {
                        "word": word,
                        "phonetic": phonetic or existing.get("phonetic", ""),
                        "translation": translation or existing.get("translation", ""),
                        "article_id": article_id or existing.get("article_id", ""),
                        "article_title": article_title or existing.get("article_title", ""),
                        "context": context or existing.get("context", ""),
                    }
                )
                entry = existing
            else:
                entry = {
                    "word": word,
                    "phonetic": phonetic,
                    "translation": translation,
                    "article_id": article_id,
                    "article_title": article_title,
                    "context": context,
                    "added_at": now,
                }
                self._entries.append(entry)
            self._save()
            return dict(entry)

    def remove(self, word: str) -> bool:
        """
        删除生词条目。

        @param word 单词
        @return 是否删除了条目
        @author user-lwl
        @date 2026-12-17
        """
        with self._lock:
            target = (word or "").strip().lower()
            before = len(self._entries)
            self._entries = [e for e in self._entries if str(e.get("word", "")).strip().lower() != target]
            changed = len(self._entries) != before
            if changed:
                self._save()
            return changed

    def clear(self) -> None:
        """
        清空生词本。

        @author user-lwl
        @date 2026-12-17
        """
        with self._lock:
            self._entries = []
            self._save()

    def _save(self) -> None:
        """保存生词本到磁盘。"""
        try:
            backup_file(self.path)
            atomic_write_json(self.path, {"version": 1, "entries": self._entries})
        except OSError:
            pass


class CacheStore:
    """翻译缓存存储（按原文哈希缓存，限制最大条数）。"""

    def __init__(self, path: Path):
        """
        加载翻译缓存。

        @param path cache.json 路径
        @author user-lwl
        @date 2026-12-17
        """
        self.path = path
        self._lock = threading.RLock()
        raw = read_json_safe(path, {"entries": {}})
        entries = raw.get("entries") if isinstance(raw, dict) else None
        # 过滤掉损坏的非字典缓存项，避免后续淘汰排序时报错
        if isinstance(entries, dict):
            self._entries: dict[str, dict[str, Any]] = {k: v for k, v in entries.items() if isinstance(v, dict)}
        else:
            self._entries = {}

    def get(self, source_text: str) -> dict[str, Any] | None:
        """
        查询缓存。

        @param source_text 原文
        @return 含 dst/provider/ts 的缓存条目，未命中返回 None
        @author user-lwl
        @date 2026-12-17
        """
        key = make_cache_key(source_text)
        with self._lock:
            entry = self._entries.get(key)
            return dict(entry) if isinstance(entry, dict) else None

    def set(self, source_text: str, translated_text: str, provider: str = "") -> None:
        """
        写入缓存并持久化。

        @param source_text 原文
        @param translated_text 译文
        @param provider 翻译服务名称
        @author user-lwl
        @date 2026-12-17
        """
        if not source_text.strip() or not translated_text.strip():
            return
        key = make_cache_key(source_text)
        with self._lock:
            self._entries[key] = {
                "src": source_text[:400],
                "dst": translated_text,
                "provider": provider,
                "ts": int(datetime.now().timestamp()),
            }
            if len(self._entries) > MAX_CACHE_ENTRIES:
                def _entry_ts(item: tuple[str, dict[str, Any]]) -> int:
                    try:
                        return int(item[1].get("ts") or 0)
                    except (TypeError, ValueError):
                        return 0

                ordered = sorted(self._entries.items(), key=_entry_ts, reverse=True)
                self._entries = dict(ordered[:MAX_CACHE_ENTRIES])
            try:
                atomic_write_json(self.path, {"version": 1, "entries": self._entries})
            except OSError:
                pass

    def clear(self) -> None:
        """
        清空翻译缓存。

        @author user-lwl
        @date 2026-12-17
        """
        with self._lock:
            self._entries = {}
            try:
                atomic_write_json(self.path, {"version": 1, "entries": {}})
            except OSError:
                pass


@dataclass
class AppData:
    """应用数据集合：存储对象与资源路径。"""

    data_dir: Path
    builtin_path: Path
    dict_path: Path
    settings: SettingsStore
    library: LibraryStore
    vocab: VocabStore
    cache: CacheStore
    notes: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        data_dir: str | Path | None = None,
        builtin_path: str | Path | None = None,
        dict_path: str | Path | None = None,
    ) -> "AppData":
        """
        创建应用数据对象并加载全部存储。

        @param data_dir 可选用户数据目录（默认使用系统 AppData）
        @param builtin_path 可选内置文章库路径
        @param dict_path 可选离线词典路径
        @return AppData 实例
        @author user-lwl
        @date 2026-12-17
        """
        directory = Path(data_dir) if data_dir else ensure_user_data_dir()
        directory.mkdir(parents=True, exist_ok=True)
        builtin = Path(builtin_path) if builtin_path else resource_path(BUILTIN_ARTICLES_RESOURCE)
        dictionary = Path(dict_path) if dict_path else resource_path(DICT_RESOURCE)
        settings = SettingsStore(directory / "settings.json")
        library = LibraryStore(builtin, directory / "user_articles.json")
        vocab = VocabStore(directory / "vocab.json")
        cache = CacheStore(directory / "cache.json")
        return cls(
            data_dir=directory,
            builtin_path=builtin,
            dict_path=dictionary,
            settings=settings,
            library=library,
            vocab=vocab,
            cache=cache,
        )
