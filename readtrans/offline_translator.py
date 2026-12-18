# -*- coding: utf-8 -*-
"""
离线英译中翻译引擎。

基于量化后的 OPUS-MT（MarianMT）英中翻译 ONNX 模型与本地分词器，
完全在本地 CPU 上完成短语、句子、段落与长文本翻译，不发起任何网络请求。
模型随程序打包在 resources/translate 目录中。

作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import os
import re
import sys
import threading
from pathlib import Path
from typing import Any

from .paths import resource_path

# 离线模型所在目录（相对于 resources）
OFFLINE_MODEL_DIR = "translate"

# 运行所需的模型文件
OFFLINE_MODEL_FILES = (
    "encoder_model_quantized.onnx",
    "decoder_model_quantized.onnx",
    "decoder_with_past_model_quantized.onnx",
    "tokenizer.json",
)

# MarianMT 词表与特殊符号编号（与模型 config.json 保持一致）
PAD_TOKEN_ID = 65000
EOS_TOKEN_ID = 0
DECODER_START_TOKEN_ID = 65000
MAX_SOURCE_TOKENS = 480
MAX_NEW_TOKENS = 384

# 束搜索参数：4 路束搜索 + 长度惩罚，兼顾译文完整度与 CPU 耗时
BEAM_SIZE = 4
LENGTH_PENALTY_ALPHA = 1.2

# 英文常见缩写（句末遇到这些词时不拆分句子）
_ABBREVIATIONS = {
    "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "mt", "rev", "gen", "col", "lt", "sgt",
    "vs", "etc", "inc", "ltd", "co", "corp", "no", "nos", "fig", "figs", "vol", "pp", "p",
    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
    "e.g", "i.e", "a.m", "p.m", "u.s", "u.k", "u.n", "ph.d", "b.a", "m.a",
}

# 中文标点与汉字区间
_CJK = r"\u4e00-\u9fff\u3400-\u4dbf"

# 截断兜底：句末出现这些标点时认为译文可能未完成
_INCOMPLETE_ENDINGS = (",", "，", "、", ";", "；", ":", "：", "—", "-")

# 打包环境下 add_dll_directory 返回的句柄需要保持存活
_DLL_DIR_HANDLES: list[Any] = []


class OfflineTranslateError(Exception):
    """离线翻译失败时抛出的用户可读异常。"""


def preload_runtime() -> None:
    """
    在主线程预先导入推理依赖（numpy / onnxruntime / tokenizers）。

    Qt 线程池工作线程首次导入本地扩展模块时可能导致进程崩溃，
    因此在主线程创建翻译服务时提前完成导入；依赖缺失时留待翻译时报错。

    @author user-lwl
    @date 2026-12-17
    """
    try:
        # 打包环境下 onnxruntime 以数据目录随包释放，需要把 _MEIPASS 与 capi 目录加入搜索路径
        if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
            base = Path(sys._MEIPASS)
            if str(base) not in sys.path:
                sys.path.insert(0, str(base))
            capi_dir = base / "onnxruntime" / "capi"
            if capi_dir.is_dir() and hasattr(os, "add_dll_directory"):
                try:
                    handle = os.add_dll_directory(str(capi_dir))
                    _DLL_DIR_HANDLES.append(handle)
                except Exception:
                    pass
        import numpy  # noqa: F401
        import onnxruntime  # noqa: F401
        import tokenizers  # noqa: F401
    except Exception:
        pass


def _is_abbreviation_end(piece: str) -> bool:
    """
    判断当前片段是否以常见缩写结尾（用于避免错误断句）。

    @param piece 已切分的句子片段
    @return 是否应以缩写看待
    @author user-lwl
    @date 2026-12-17
    """
    cleaned = piece.strip().strip("\"'“”‘’()[]{}").rstrip(".")
    if not cleaned:
        return False
    last = re.split(r"\s+", cleaned)[-1].lower()
    if last in _ABBREVIATIONS:
        return True
    # 单个大写字母或由点分隔的缩写（如 U.S、Ph.D、J.K）
    if re.fullmatch(r"(?:[a-z]\.){1,4}[a-z]?", last):
        return True
    if re.fullmatch(r"[a-z]", last) and piece.rstrip().endswith("."):
        raw_last = re.split(r"\s+", piece.strip())[-1]
        return raw_last[:1].isupper()
    return False


def _split_long_piece(piece: str, max_chars: int) -> list[str]:
    """
    将过长的句子片段按标点或空格切分为不超过 max_chars 的小块。

    @param piece 原文片段
    @param max_chars 单块最大字符数
    @return 切分后的片段列表
    @author user-lwl
    @date 2026-12-17
    """
    piece = piece.strip()
    chunks: list[str] = []
    while len(piece) > max_chars:
        window = piece[:max_chars]
        cut = -1
        for sep in ("; ", ": ", " — ", " - ", ", ", " "):
            pos = window.rfind(sep)
            if pos > max_chars // 3:
                cut = pos + len(sep.rstrip())
                break
        if cut <= 0:
            cut = max_chars
        head = piece[:cut].strip()
        if head:
            chunks.append(head)
        piece = piece[cut:].strip()
    if piece:
        chunks.append(piece)
    return chunks


def split_for_translation(text: str, max_chars: int = 320) -> list[str]:
    """
    将英文文本切分为适合逐句离线翻译的小块。

    先按句末标点拆分，再通过缩写表合并误拆片段，最后对超长句子按逗号或空格继续切分。

    @param text 英文原文
    @param max_chars 单块建议最大字符数
    @return 文本块列表
    @author user-lwl
    @date 2026-12-17
    """
    source = " ".join((text or "").replace("\u00a0", " ").split())
    if not source:
        return []
    raw_parts = re.split(r"(?<=[.!?])\s+", source)
    merged: list[str] = []
    for part in raw_parts:
        part = part.strip()
        if not part:
            continue
        if merged and _is_abbreviation_end(merged[-1]):
            merged[-1] = merged[-1] + " " + part
        else:
            merged.append(part)
    chunks: list[str] = []
    for piece in merged:
        chunks.extend(_split_long_piece(piece, max_chars))
    return chunks


def split_clauses(sentence: str) -> list[str]:
    """
    按逗号、分号、冒号把英文句子拆成若干从句（用于翻译截断时的兜底重译）。

    仅在标点后紧跟空白时切分，避免拆开数字（如 3,000）与普通单词。

    @param sentence 英文句子
    @return 从句列表
    @author user-lwl
    @date 2026-12-17
    """
    parts = re.split(r"(?<=[,;:])\s+", sentence.strip())
    clauses: list[str] = []
    for part in parts:
        cleaned = part.strip().rstrip(",;:").strip()
        if cleaned:
            clauses.append(cleaned)
    return clauses


def polish_chinese(text: str) -> str:
    """
    整理模型输出的中文文本：去除汉字间多余空格并把中文语境下的半角标点转为全角。

    @param text 模型原始输出
    @return 整理后的中文译文
    @author user-lwl
    @date 2026-12-17
    """
    result = (text or "").replace("\u3000", " ").strip()
    if not result:
        return ""
    # 汉字之间的空格去掉，标点周围空格去掉
    result = re.sub(rf"(?<=[{_CJK}])[ \t]+(?=[{_CJK}])", "", result)
    result = re.sub(rf"(?<=[{_CJK}])[ \t]+(?=[，。；：！？、])", "", result)
    result = re.sub(r"(?<=[，。；：！？、])[ \t]+", "", result)
    # 中文语境下半角标点转全角（数字、英文内部的标点保持不变）
    result = re.sub(r"(?<![A-Za-z0-9])\s*,\s*(?![A-Za-z0-9])", "，", result)
    result = re.sub(r"(?<![A-Za-z0-9])\s*;\s*(?![A-Za-z0-9])", "；", result)
    result = re.sub(r"(?<![A-Za-z0-9])\s*:\s*(?![A-Za-z0-9])", "：", result)
    result = re.sub(r"(?<![A-Za-z0-9])\s*!\s*", "！", result)
    result = re.sub(r"(?<![A-Za-z0-9])\s*\?\s*", "？", result)
    result = re.sub(rf"(?<=[{_CJK}）)])\.(?=\s|$)", "。", result)
    result = re.sub(r"(?<![A-Za-z0-9])\.(?![A-Za-z0-9])", "。", result)
    # 清理句首句末遗留标点空格
    result = re.sub(r"\s*([，。；：！？])\s*", r"\1", result)
    result = re.sub(r"[ \t]{2,}", " ", result)
    result = re.sub(r"^[ \t]+|[ \t]+$", "", result)
    return result


class OfflineTranslator:
    """离线神经机器翻译引擎（OPUS-MT en-zh ONNX int8，本地 CPU 推理）。"""

    def __init__(self, model_dir: str | Path | None = None, threads: int | None = None):
        """
        初始化离线翻译引擎（模型延迟加载，首次翻译时才占用内存）。

        @param model_dir 模型目录，默认使用随程序打包的 resources/translate
        @param threads 推理线程数，默认取 CPU 核数并限制在 1-8 之间
        @author user-lwl
        @date 2026-12-17
        """
        self.model_dir = Path(model_dir) if model_dir else resource_path(OFFLINE_MODEL_DIR)
        self.threads = int(threads) if threads else max(1, min(8, os.cpu_count() or 2))
        self._load_lock = threading.Lock()
        self._infer_lock = threading.Lock()
        self._loaded = False
        self._np: Any = None
        self._tokenizer: Any = None
        self._encoder: Any = None
        self._decoder: Any = None
        self._decoder_past: Any = None
        self._past_input_names: list[str] = []
        self._past_output_names: list[str] = []
        self._first_output_names: list[str] = []

    def missing_files(self) -> list[str]:
        """
        返回缺失的模型文件列表。

        @return 缺失文件名列表（全部存在时为空）
        @author user-lwl
        @date 2026-12-17
        """
        return [name for name in OFFLINE_MODEL_FILES if not (self.model_dir / name).is_file()]

    @property
    def is_ready(self) -> bool:
        """模型文件是否齐全。"""
        return not self.missing_files()

    @property
    def is_loaded(self) -> bool:
        """模型是否已在内存中加载。"""
        return self._loaded

    def _ensure_loaded(self) -> None:
        """
        加载分词器与三个 ONNX 会话（编码器、首步解码器、带缓存解码器）。

        @raises OfflineTranslateError 模型缺失或初始化失败时抛出
        @author user-lwl
        @date 2026-12-17
        """
        if self._loaded:
            return
        with self._load_lock:
            if self._loaded:
                return
            missing = self.missing_files()
            if missing:
                raise OfflineTranslateError(f"离线翻译模型文件缺失：{', '.join(missing)}")
            try:
                import numpy as np
                import onnxruntime as ort
                from tokenizers import Tokenizer
            except Exception as exc:  # 依赖组件异常
                raise OfflineTranslateError(f"离线翻译组件加载失败：{exc}") from exc
            options = ort.SessionOptions()
            options.intra_op_num_threads = self.threads
            options.inter_op_num_threads = 1
            options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            options.log_severity_level = 3
            try:
                tokenizer = Tokenizer.from_file(str(self.model_dir / "tokenizer.json"))
                encoder = ort.InferenceSession(
                    str(self.model_dir / "encoder_model_quantized.onnx"),
                    sess_options=options,
                    providers=["CPUExecutionProvider"],
                )
                decoder = ort.InferenceSession(
                    str(self.model_dir / "decoder_model_quantized.onnx"),
                    sess_options=options,
                    providers=["CPUExecutionProvider"],
                )
                decoder_past = ort.InferenceSession(
                    str(self.model_dir / "decoder_with_past_model_quantized.onnx"),
                    sess_options=options,
                    providers=["CPUExecutionProvider"],
                )
            except Exception as exc:
                raise OfflineTranslateError(f"离线翻译模型初始化失败：{exc}") from exc
            self._np = np
            self._tokenizer = tokenizer
            self._encoder = encoder
            self._decoder = decoder
            self._decoder_past = decoder_past
            self._past_input_names = [i.name for i in decoder_past.get_inputs() if i.name.startswith("past_key_values.")]
            self._past_output_names = [o.name.replace("present.", "past_key_values.") for o in decoder_past.get_outputs()[1:]]
            self._first_output_names = [o.name.replace("present.", "past_key_values.") for o in decoder.get_outputs()[1:]]
            self._loaded = True

    def close(self) -> None:
        """
        释放模型会话占用的内存（下次翻译时会重新加载）。

        @author user-lwl
        @date 2026-12-17
        """
        with self._load_lock:
            self._loaded = False
            self._tokenizer = None
            self._encoder = None
            self._decoder = None
            self._decoder_past = None
            self._past_input_names = []
            self._past_output_names = []
            self._first_output_names = []

    def translate(self, text: str, cancel_event: Any = None) -> str:
        """
        翻译英文文本：自动分句，逐句离线推理后拼接为中文。

        @param text 英文原文（短语、句子或段落）
        @param cancel_event 可选取消事件（threading.Event），置位后在句间抛出 TranslationCancelled
        @return 中文译文（非英文文本原样返回）
        @raises OfflineTranslateError 模型加载或推理失败时抛出
        @author user-lwl
        @date 2026-12-17
        """
        source = " ".join((text or "").replace("\u00a0", " ").split())
        if not source:
            return ""
        if not re.search(r"[A-Za-z]", source):
            return source
        self._ensure_loaded()
        chunks = split_for_translation(source)
        outputs: list[str] = []
        for chunk in chunks:
            if cancel_event is not None and cancel_event.is_set():
                from .translator import TranslationCancelled

                raise TranslationCancelled()
            translated = self._translate_sentence(chunk)
            if translated:
                outputs.append(translated)
        return polish_chinese("".join(outputs))

    def translate_chunk(self, chunk: str) -> str:
        """
        翻译单个不超过模型长度限制的文本块（不做分句）。

        @param chunk 英文文本块
        @return 中文译文
        @raises OfflineTranslateError 模型加载或推理失败时抛出
        @author user-lwl
        @date 2026-12-17
        """
        self._ensure_loaded()
        return polish_chinese(self._translate_chunk_raw(chunk))

    def _translate_sentence(self, chunk: str) -> str:
        """
        翻译单个句子；若模型在逗号等标点处提前截断，则按从句拆开重译后拼接。

        @param chunk 英文句子
        @return 中文译文
        @raises OfflineTranslateError 推理失败时抛出
        @author user-lwl
        @date 2026-12-17
        """
        raw = self._translate_chunk_raw(chunk)
        polished = polish_chinese(raw)
        if not polished:
            return ""
        if polished.endswith(_INCOMPLETE_ENDINGS) and len(chunk) > 24:
            clauses = split_clauses(chunk)
            if len(clauses) > 1:
                pieces: list[str] = []
                for clause in clauses:
                    piece = polish_chinese(self._translate_chunk_raw(clause))
                    if not piece:
                        pieces = []
                        break
                    pieces.append(piece)
                if pieces:
                    joined = ""
                    for piece in pieces:
                        piece = piece.strip()
                        if not piece:
                            continue
                        if joined and joined[-1] not in "，。；：！？、,.;:!?":
                            joined += "，"
                        joined += piece
                    merged = polish_chinese(joined)
                    if len(merged) > len(polished) + 2:
                        return merged
        return polished

    def _log_softmax(self, logits: Any) -> Any:
        """
        对最后一维做数值稳定的 log-softmax。

        @param logits 形状 (batch, vocab) 的 logits 数组
        @return 对数概率数组
        @author user-lwl
        @date 2026-12-17
        """
        shifted = logits - logits.max(axis=-1, keepdims=True)
        log_sum = self._np.log(self._np.exp(shifted).sum(axis=-1, keepdims=True))
        return shifted - log_sum

    def _translate_chunk_raw(self, chunk: str) -> str:
        """
        对单个文本块执行束搜索解码（编码器 + 首步解码器 + 带缓存解码器）。

        @param chunk 英文文本块
        @return 模型解码出的中文文本（未做标点整理）
        @raises OfflineTranslateError 推理失败时抛出
        @author user-lwl
        @date 2026-12-17
        """
        np = self._np
        with self._infer_lock:
            try:
                encoded = self._tokenizer.encode(chunk)
                ids = list(encoded.ids)
                if len(ids) > MAX_SOURCE_TOKENS:
                    ids = ids[:MAX_SOURCE_TOKENS]
                    if ids and ids[-1] != EOS_TOKEN_ID:
                        ids[-1] = EOS_TOKEN_ID
                if not ids:
                    return ""
                input_ids = np.array([ids], dtype=np.int64)
                attention_mask = np.ones_like(input_ids, dtype=np.int64)
                hidden = self._encoder.run(None, {"input_ids": input_ids, "attention_mask": attention_mask})[0]

                # 首步解码：不携带缓存，得到首词分布与各层完整 KV 状态
                first_out = self._decoder.run(
                    None,
                    {
                        "input_ids": np.array([[DECODER_START_TOKEN_ID]], dtype=np.int64),
                        "encoder_hidden_states": hidden,
                        "encoder_attention_mask": attention_mask,
                    },
                )
                first_logits = first_out[0][0, -1, :].copy()
                first_logits[PAD_TOKEN_ID] = -np.inf
                log_probs = self._log_softmax(first_logits)
                top_tokens = np.argsort(-log_probs)[:BEAM_SIZE]
                active: list[dict[str, Any]] = []
                finished: list[tuple[list[int], float]] = []
                for token in top_tokens:
                    token_id = int(token)
                    score = float(log_probs[token_id])
                    if token_id == EOS_TOKEN_ID:
                        finished.append(([], score))
                    else:
                        active.append({"tokens": [token_id], "score": score})
                if not active:
                    return ""

                base_past = {name: arr for name, arr in zip(self._first_output_names, first_out[1:])}
                beam_count = len(active)
                past = {name: np.repeat(arr, beam_count, axis=0) for name, arr in base_past.items()}
                max_new = min(MAX_NEW_TOKENS, max(20, len(ids) * 2 + 10))
                step = 1
                while active and step < max_new:
                    current = len(active)
                    last_tokens = np.array([[beam["tokens"][-1]] for beam in active], dtype=np.int64)
                    feeds: dict[str, Any] = {
                        "input_ids": last_tokens,
                        "encoder_attention_mask": np.repeat(attention_mask, current, axis=0),
                    }
                    for name in self._past_input_names:
                        feeds[name] = past[name]
                    outs = self._decoder_past.run(None, feeds)
                    logits = outs[0][:, -1, :].copy()
                    logits[:, PAD_TOKEN_ID] = -np.inf
                    log_probs = self._log_softmax(logits)
                    new_decoder_past = {name: arr for name, arr in zip(self._past_output_names, outs[1:])}

                    top_k = min(log_probs.shape[1], BEAM_SIZE * 2)
                    candidates: list[tuple[float, int, int]] = []
                    for i, beam in enumerate(active):
                        idx = np.argpartition(-log_probs[i], top_k - 1)[:top_k]
                        for token in idx:
                            candidates.append((float(beam["score"] + log_probs[i, token]), i, int(token)))
                    candidates.sort(key=lambda item: -item[0])

                    capacity = BEAM_SIZE - len(finished)
                    new_active: list[dict[str, Any]] = []
                    new_finished: list[tuple[list[int], float]] = []
                    for score, parent, token in candidates:
                        if len(new_active) + len(new_finished) >= capacity:
                            break
                        if token == EOS_TOKEN_ID:
                            new_finished.append((list(active[parent]["tokens"]), score))
                        else:
                            new_active.append(
                                {
                                    "tokens": active[parent]["tokens"] + [token],
                                    "score": score,
                                    "parent": parent,
                                }
                            )
                    finished.extend(new_finished)
                    if not new_active:
                        active = []
                        break
                    parent_index = np.array([beam["parent"] for beam in new_active], dtype=np.int64)
                    past = {
                        name: (new_decoder_past[name] if name in new_decoder_past else past[name])[parent_index]
                        for name in self._past_input_names
                    }
                    active = new_active
                    step += 1

                for beam in active:
                    finished.append((beam["tokens"], beam["score"]))
                if not finished:
                    return ""

                def normalized(entry: tuple[list[int], float]) -> float:
                    tokens, score = entry
                    return score / (((5 + len(tokens)) / 6) ** LENGTH_PENALTY_ALPHA)

                best_tokens, _best_score = max(finished, key=normalized)
                if not best_tokens:
                    return ""
                return self._tokenizer.decode(best_tokens, skip_special_tokens=True).strip()
            except Exception as exc:
                raise OfflineTranslateError(f"离线翻译推理失败：{exc}") from exc
