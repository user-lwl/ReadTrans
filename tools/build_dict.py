# -*- coding: utf-8 -*-
"""
构建离线英汉词典 resources/dict.db。

数据来源：ECDICT（https://github.com/skywind3000/ECDICT，MIT License）。
为避免可执行文件过大，仅保留以下词条：
1. 带考试标签、词频、柯林斯/牛津星级标注的常用词；
2. 内置真题文章中出现的全部单词；
同时从 exchange 字段生成“词形 -> 词元”映射表，用于离线词形还原查询。

作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import csv
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSV_FILE = ROOT / ".cache" / "src" / "ecdict_full.csv"
CORPUS_FILE = ROOT / "resources" / "builtin_articles.json"
OUT_FILE = ROOT / "resources" / "dict.db"

# 允许进入词典的词形字符集（排除音标、生僻符号与过长短语）
WORD_PATTERN = re.compile(r"[A-Za-z][A-Za-z'’.\- ]{0,39}")


def collect_wanted_tokens() -> set[str]:
    """
    收集内置真题文章中出现的全部单词及其派生查询形式。

    @return 小写单词集合
    @author user-lwl
    @date 2026-12-17
    """
    wanted: set[str] = set()
    if not CORPUS_FILE.exists():
        return wanted
    data = json.loads(CORPUS_FILE.read_text(encoding="utf-8"))
    for article in data.get("articles", []):
        for para in article.get("paragraphs", []):
            for token in re.findall(r"[A-Za-z][A-Za-z'’\-]*", para.get("en", "")):
                token = token.strip("'’-").replace("’", "'").lower()
                if not token:
                    continue
                wanted.add(token)
                # 所有格形式 America's -> america
                if token.endswith("'s") and len(token) > 3:
                    wanted.add(token[:-2])
                # 连字符复合词拆分，保证各组成部分可查
                if "-" in token:
                    for part in token.split("-"):
                        part = part.strip("'")
                        if len(part) >= 2:
                            wanted.add(part)
    return wanted


def should_keep(row: dict[str, str], wanted: set[str]) -> bool:
    """
    判断某个 ECDICT 词条是否保留。

    @param row ECDICT 原始行
    @param wanted 内置文章单词集合
    @return 是否保留
    @author user-lwl
    @date 2026-12-17
    """
    word = (row.get("word") or "").strip()
    translation = (row.get("translation") or "").strip()
    if not word or not translation or not WORD_PATTERN.fullmatch(word):
        return False
    key = word.replace("’", "'").lower()
    if "." in word or len(word) > 32:
        # 过滤缩写与超长词组，避免词典膨胀
        return False
    tag = (row.get("tag") or "").strip()
    frq = int(row.get("frq") or 0)
    bnc = int(row.get("bnc") or 0)
    collins = (row.get("collins") or "").strip()
    oxford = (row.get("oxford") or "").strip()
    if tag or frq > 0 or bnc > 0 or collins not in ("", "0") or oxford not in ("", "0"):
        return True
    if key in wanted or word in wanted:
        return True
    return False


def entry_score(word: str, key: str, row: dict[str, str]) -> int:
    """
    计算重复词条的保留优先级，优先保留小写词形与信息完整的词条。

    @param word 展示词形
    @param key 小写查询键
    @param row 词条数据
    @return 评分，越高越优先
    @author user-lwl
    @date 2026-12-17
    """
    score = 0
    if word.lower() == key:
        score += 4
    if (row.get("tag") or "").strip():
        score += 2
    if int(row.get("frq") or 0) > 0:
        score += 2
    if (row.get("phonetic") or "").strip():
        score += 1
    if (row.get("exchange") or "").strip():
        score += 1
    return score


def parse_exchange(exchange: str) -> list[str]:
    """
    解析 ECDICT 的 exchange 字段，提取动词/名词变形。

    @param exchange 形如 p:paid/d:paid/i:paying/3:pays 的字符串
    @return 变形词列表
    @author user-lwl
    @date 2026-12-17
    """
    forms: list[str] = []
    for item in (exchange or "").split("/"):
        if ":" not in item:
            continue
        _, form = item.split(":", 1)
        form = form.strip().replace("’", "'").lower()
        if not form or not re.fullmatch(r"[a-z][a-z'\-]{0,31}", form):
            continue
        forms.append(form)
    return forms


def main() -> int:
    """
    读取 ECDICT CSV，筛选并生成 SQLite 词典。

    @return 进程退出码，0 表示成功
    @author user-lwl
    @date 2026-12-17
    """
    if not CSV_FILE.exists():
        print(f"未找到词典源文件：{CSV_FILE}", file=sys.stderr)
        return 1
    wanted = collect_wanted_tokens()
    print(f"内置文章词汇量：{len(wanted)}")

    entries: dict[str, dict[str, object]] = {}
    total = 0
    with CSV_FILE.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            total += 1
            if not should_keep(row, wanted):
                continue
            word = row["word"].strip().replace("’", "'")
            key = word.lower()
            score = entry_score(word, key, row)
            old = entries.get(key)
            if old is not None and int(old["_score"]) >= score:
                continue
            entries[key] = {
                "key": key,
                "word": word,
                "phonetic": (row.get("phonetic") or "").strip(),
                "translation": (row.get("translation") or "").strip().replace("\\n", "\n"),
                "definition": (row.get("definition") or "").strip().replace("\\n", "\n"),
                "pos": (row.get("pos") or "").strip(),
                "tag": (row.get("tag") or "").strip(),
                "exchange": (row.get("exchange") or "").strip(),
                "bnc": int(row.get("bnc") or 0),
                "frq": int(row.get("frq") or 0),
                "collins": (row.get("collins") or "").strip(),
                "oxford": (row.get("oxford") or "").strip(),
                "_score": score,
            }

    # 生成词形还原映射
    form_map: dict[str, str] = {}
    for key, entry in entries.items():
        for form in parse_exchange(str(entry["exchange"])):
            if form == key or len(form) < 2:
                continue
            # 若该变形本身已是独立词条，则优先直接命中自身，仍可保留该映射
            form_map.setdefault(form, key)

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    if OUT_FILE.exists():
        OUT_FILE.unlink()
    conn = sqlite3.connect(str(OUT_FILE))
    try:
        conn.execute("PRAGMA journal_mode=DELETE")
        conn.execute("PRAGMA synchronous=OFF")
        conn.execute(
            """
            CREATE TABLE entries (
                key TEXT PRIMARY KEY,
                word TEXT NOT NULL,
                phonetic TEXT NOT NULL DEFAULT '',
                translation TEXT NOT NULL,
                definition TEXT NOT NULL DEFAULT '',
                pos TEXT NOT NULL DEFAULT '',
                tag TEXT NOT NULL DEFAULT '',
                exchange TEXT NOT NULL DEFAULT '',
                bnc INTEGER NOT NULL DEFAULT 0,
                frq INTEGER NOT NULL DEFAULT 0,
                collins TEXT NOT NULL DEFAULT '',
                oxford TEXT NOT NULL DEFAULT ''
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE forms (
                form TEXT NOT NULL,
                base_key TEXT NOT NULL,
                PRIMARY KEY (form, base_key)
            ) WITHOUT ROWID
            """
        )
        conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.executemany(
            """
            INSERT INTO entries(key, word, phonetic, translation, definition, pos, tag, exchange, bnc, frq, collins, oxford)
            VALUES (:key, :word, :phonetic, :translation, :definition, :pos, :tag, :exchange, :bnc, :frq, :collins, :oxford)
            """,
            [
                {k: v for k, v in entry.items() if k != "_score"}
                for entry in entries.values()
            ],
        )
        conn.executemany(
            "INSERT OR IGNORE INTO forms(form, base_key) VALUES (?, ?)",
            sorted(form_map.items()),
        )
        conn.executemany(
            "INSERT INTO meta(key, value) VALUES (?, ?)",
            [
                ("source", "ECDICT (https://github.com/skywind3000/ECDICT)"),
                ("license", "MIT License"),
                ("entries", str(len(entries))),
                ("forms", str(len(form_map))),
                ("built_at", "2026-12-17"),
            ],
        )
        conn.commit()
        conn.execute("VACUUM")
    finally:
        conn.close()

    size_mb = OUT_FILE.stat().st_size / 1024 / 1024
    print(f"原始词条：{total}")
    print(f"收录词条：{len(entries)}，词形映射：{len(form_map)}")
    print(f"已生成：{OUT_FILE}（{size_mb:.2f} MB）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
