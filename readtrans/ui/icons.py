# -*- coding: utf-8 -*-
"""
矢量图标与品牌标志。

使用内联 SVG 经 QtSvg 渲染为高分辨率位图，保证在 100%-200% 缩放下都清晰锐利。
作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

from functools import lru_cache

from PyQt5.QtCore import QByteArray, QRectF, Qt
from PyQt5.QtGui import QIcon, QPainter, QPixmap
from PyQt5.QtSvg import QSvgRenderer

from . import theme

# 品牌标志：墨绿圆角方块 + 打开的书本 + 琥珀色圆点
BRAND_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<defs>
  <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="#2C856E"/>
    <stop offset="1" stop-color="#175546"/>
  </linearGradient>
</defs>
<rect width="64" height="64" rx="18" fill="url(#g)"/>
<path d="M13 21c7-2.6 12.5-1.6 19 2.6 6.5-4.2 12-5.2 19-2.6v23.5c-7-2.2-12.5-1.4-19 2.5-6.5-3.9-12-4.7-19-2.5z" fill="#FFF9EC"/>
<path d="M32 23.6v23.4" stroke="#1E6B58" stroke-width="2.4" stroke-linecap="round"/>
<path d="M19 29c4-.8 6.7-.4 9.4 1.1M19 35c4-.8 6.7-.4 9.4 1.1M36.6 30.1c2.7-1.5 5.4-1.9 9.4-1.1M36.6 36.1c2.7-1.5 5.4-1.9 9.4-1.1" stroke="#9DBFB4" stroke-width="2" stroke-linecap="round" fill="none"/>
<circle cx="47.5" cy="16.5" r="4.8" fill="#E7A84B"/>
</svg>"""

# 线性图标（24x24 视图框，统一描边风格）
_ICON_PATHS: dict[str, str] = {
    "upload": '<path d="M12 16V4M7.5 8.5 12 4l4.5 4.5M4 17v2.5A1.5 1.5 0 0 0 5.5 21h13a1.5 1.5 0 0 0 1.5-1.5V17"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20.5 20.5-4.4-4.4"/>',
    "translate": '<path d="M4 5h9M8.5 3v2M5.2 5c1 4 3.8 6.8 7.8 8M11.2 5c-1 4-3.8 6.8-7.8 8M13.5 20l3.5-8 3.5 8M14.8 17h4.4"/>',
    "copy": '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/>',
    "settings": '<path d="M4 7h8M16 7h4M4 12h3M11 12h9M4 17h9M17 17h3"/><circle cx="14" cy="7" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="15" cy="17" r="2"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>',
    "sidebar": '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M9 4v16M5.8 8h1M5.8 11h1"/>',
    "panel_right": '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M15 4v16M5.8 8h3M5.8 11.5h3"/>',
    "edit": '<path d="M4 20h4l10.5-10.5a2.1 2.1 0 0 0-3-3L5 17z"/><path d="m13.5 7.5 3 3"/>',
    "trash": '<path d="M4 7h16M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13M10 11v5.5M14 11v5.5"/>',
    "lock": '<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5M12 14.5v2.5"/>',
    "doc": '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 15.5h6M9 8.5h2"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    "close": '<path d="M6 6l12 12M18 6 6 18"/>',
    "refresh": '<path d="M20 11a8 8 0 0 0-14.3-4.2L4 8.5M4 4v4.5h4.5M4 13a8 8 0 0 0 14.3 4.2L20 15.5M20 20v-4.5h-4.5"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7.5V12l3 2"/>',
    "book": '<path d="M3 5.5c3-1 6.2-.6 9 1.8 2.8-2.4 6-2.8 9-1.8v13c-3-1-6.2-.6-9 1.8-2.8-2.4-6-2.8-9-1.8z"/><path d="M12 7.3v13"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "link": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1.5 1.5"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1.5-1.5"/>',
    "eye": '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/>',
    "spark": '<path d="M12 3l1.8 5.4L19 10l-5.2 1.6L12 17l-1.8-5.4L5 10l5.2-1.6z"/><path d="M18.5 15.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z"/>',
}


def _render_svg(svg: str, size: int, dpr: float = 2.0) -> QPixmap:
    """
    将 SVG 渲染为指定逻辑尺寸的高分辨率位图。

    @param svg SVG 字符串
    @param size 逻辑像素尺寸
    @param dpr 设备像素比
    @return QPixmap
    @author user-lwl
    @date 2026-12-17
    """
    pixel = max(1, int(round(size * dpr)))
    pixmap = QPixmap(pixel, pixel)
    pixmap.fill(Qt.transparent)
    pixmap.setDevicePixelRatio(dpr)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()
    return pixmap


def _icon_svg(name: str, color: str, stroke_width: float = 1.8) -> str:
    """
    生成线性图标的完整 SVG 字符串。

    @param name 图标名称
    @param color 描边颜色
    @param stroke_width 描边宽度
    @return SVG 字符串
    @author user-lwl
    @date 2026-12-17
    """
    body = _ICON_PATHS.get(name, _ICON_PATHS["doc"])
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="{stroke_width}" stroke-linecap="round" stroke-linejoin="round">'
        f"{body}</svg>"
    )


@lru_cache(maxsize=128)
def get_icon(name: str, color: str | None = None, size: int = 18, disabled_color: str | None = None) -> QIcon:
    """
    获取线性图标（含禁用态）。

    @param name 图标名称
    @param color 图标颜色，默认次要文字色
    @param size 逻辑像素尺寸
    @param disabled_color 禁用态颜色
    @return QIcon
    @author user-lwl
    @date 2026-12-17
    """
    color = color or theme.TEXT_SECONDARY
    disabled_color = disabled_color or theme.TEXT_MUTED
    icon = QIcon()
    icon.addPixmap(_render_svg(_icon_svg(name, color), size), QIcon.Normal, QIcon.Off)
    icon.addPixmap(_render_svg(_icon_svg(name, disabled_color), size), QIcon.Disabled, QIcon.Off)
    return icon


@lru_cache(maxsize=32)
def get_toggle_icon(name: str, size: int = 19) -> QIcon:
    """
    获取可选中按钮图标（未选中为次要色，选中为主色）。

    @param name 图标名称
    @param size 逻辑像素尺寸
    @return QIcon
    @author user-lwl
    @date 2026-12-17
    """
    icon = QIcon()
    icon.addPixmap(_render_svg(_icon_svg(name, theme.TEXT_SECONDARY), size), QIcon.Normal, QIcon.Off)
    icon.addPixmap(_render_svg(_icon_svg(name, theme.ACCENT), size), QIcon.Normal, QIcon.On)
    icon.addPixmap(_render_svg(_icon_svg(name, theme.TEXT_MUTED), size), QIcon.Disabled, QIcon.Off)
    icon.addPixmap(_render_svg(_icon_svg(name, theme.TEXT_MUTED), size), QIcon.Disabled, QIcon.On)
    return icon


@lru_cache(maxsize=16)
def brand_pixmap(size: int = 42, dpr: float = 2.0) -> QPixmap:
    """
    获取品牌标志位图。

    @param size 逻辑像素尺寸
    @param dpr 设备像素比
    @return QPixmap
    @author user-lwl
    @date 2026-12-17
    """
    return _render_svg(BRAND_SVG, size, dpr)


def brand_icon() -> QIcon:
    """
    获取品牌标志图标（多尺寸）。

    @return QIcon
    @author user-lwl
    @date 2026-12-17
    """
    icon = QIcon()
    for size in (24, 32, 48, 64, 128, 256):
        icon.addPixmap(_render_svg(BRAND_SVG, size, 1.0))
    return icon
