# -*- coding: utf-8 -*-
"""
生成应用图标 resources/icon.ico。

将界面品牌 SVG 渲染为多尺寸位图并写入 ICO 容器（PNG 压缩帧），
供窗口图标与 PyInstaller 打包使用。

作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt5.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt  # noqa: E402
from PyQt5.QtGui import QImage, QPainter  # noqa: E402
from PyQt5.QtSvg import QSvgRenderer  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

from readtrans.ui.icons import BRAND_SVG  # noqa: E402

ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)


def render_png(svg: str, size: int) -> bytes:
    """
    将 SVG 渲染为指定像素尺寸的 PNG 字节。

    @param svg SVG 字符串
    @param size 像素尺寸
    @return PNG 文件字节
    @author user-lwl
    @date 2026-12-17
    """
    image = QImage(size, size, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def build_ico(svg: str, out_path: Path) -> None:
    """
    构建多尺寸 PNG 帧 ICO 文件。

    @param svg SVG 字符串
    @param out_path 输出 ico 路径
    @author user-lwl
    @date 2026-12-17
    """
    frames = [(size, render_png(svg, size)) for size in ICON_SIZES]
    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)
    entries = []
    payload = []
    for size, png in frames:
        dim = 0 if size >= 256 else size
        entries.append(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset))
        payload.append(png)
        offset += len(png)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(header + b"".join(entries) + b"".join(payload))


def main() -> int:
    """
    生成图标并校验输出。

    @return 退出码
    @author user-lwl
    @date 2026-12-17
    """
    app = QApplication.instance() or QApplication(["build_icon"])
    out_path = ROOT / "resources" / "icon.ico"
    build_ico(BRAND_SVG, out_path)
    print(f"已生成 {out_path}（{out_path.stat().st_size} 字节）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
