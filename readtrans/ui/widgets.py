# -*- coding: utf-8 -*-
"""
通用界面组件。

包含流式布局、自动省略标签与空状态提示组件。
作者：user-lwl
日期：2026-12-17
"""

from __future__ import annotations

from PyQt5.QtCore import QPoint, QRect, QSize, Qt
from PyQt5.QtGui import QPainter, QPalette
from PyQt5.QtWidgets import (
    QLabel,
    QLayout,
    QLayoutItem,
    QSizePolicy,
    QStyleOption,
    QVBoxLayout,
    QWidget,
)

from . import theme


class FlowLayout(QLayout):
    """自动换行的流式布局（用于标签、词性徽章等小组件）。"""

    def __init__(self, parent: QWidget | None = None, margin: int = 0, h_spacing: int = 6, v_spacing: int = 6):
        """
        初始化流式布局。

        @param parent 父组件
        @param margin 外边距
        @param h_spacing 水平间距
        @param v_spacing 垂直间距
        @author user-lwl
        @date 2026-12-17
        """
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._h_spacing = h_spacing
        self._v_spacing = v_spacing
        self.setContentsMargins(margin, margin, margin, margin)

    def addItem(self, item: QLayoutItem) -> None:  # noqa: N802 - Qt 命名
        """添加布局项。"""
        self._items.append(item)

    def count(self) -> int:
        """返回布局项数量。"""
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:  # noqa: N802
        """按索引获取布局项。"""
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> QLayoutItem | None:  # noqa: N802
        """移除并返回布局项。"""
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):  # noqa: N802
        """返回扩展方向。"""
        return Qt.Orientations(Qt.Orientation(0))

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        """高度是否依赖宽度。"""
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        """计算给定宽度下的高度。"""
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802
        """设置布局区域并重新排列子项。"""
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self) -> QSize:  # noqa: N802
        """返回建议尺寸。"""
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802
        """返回最小尺寸。"""
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        size += QSize(margins.left() + margins.right(), margins.top() + margins.bottom())
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        """执行流式排列；test_only 为 True 时仅计算高度。"""
        margins = self.contentsMargins()
        effective = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        x = effective.x()
        y = effective.y()
        line_height = 0
        for item in self._items:
            widget = item.widget()
            if widget is not None and widget.isHidden():
                continue
            hint = item.sizeHint()
            next_x = x + hint.width() + self._h_spacing
            if next_x - self._h_spacing > effective.right() + 1 and line_height > 0:
                x = effective.x()
                y += line_height + self._v_spacing
                next_x = x + hint.width() + self._h_spacing
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_height = max(line_height, hint.height())
        return y + line_height - rect.y() + margins.bottom()


class ElidedLabel(QLabel):
    """单行自动省略标签（用于面包屑与长标题）。"""

    def __init__(self, text: str = "", parent: QWidget | None = None, mode: Qt.TextElideMode = Qt.ElideMiddle):
        """
        初始化省略标签。

        @param text 展示文本
        @param parent 父组件
        @param mode 省略模式
        @author user-lwl
        @date 2026-12-17
        """
        super().__init__(parent)
        self._full_text = text
        self._mode = mode
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumWidth(60)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802
        """设置完整文本（不直接交给 QLabel 布局计算宽度）。"""
        self._full_text = text or ""
        self.setToolTip(self._full_text)
        self.updateGeometry()
        self.update()

    def text(self) -> str:
        """返回完整文本。"""
        return self._full_text

    def sizeHint(self) -> QSize:  # noqa: N802
        """建议尺寸不随完整文本无限增长。"""
        metrics = self.fontMetrics()
        height = max(metrics.height() + 4, 22)
        return QSize(min(max(metrics.horizontalAdvance(self._full_text), 80), 360), height)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        """最小尺寸允许压缩以触发省略。"""
        return QSize(40, super().minimumSizeHint().height())

    def paintEvent(self, event) -> None:  # noqa: N802
        """绘制省略后的文本。"""
        painter = QPainter(self)
        option = QStyleOption()
        option.initFrom(self)
        color = self.palette().color(QPalette.WindowText)
        painter.setPen(color)
        painter.setFont(self.font())
        rect = self.contentsRect()
        elided = self.fontMetrics().elidedText(self._full_text, self._mode, max(10, rect.width()))
        painter.drawText(rect, int(Qt.AlignVCenter | Qt.AlignLeft), elided)
        painter.end()


class EmptyState(QWidget):
    """带图形标记、标题、说明与可选按钮的空状态提示。"""

    def __init__(
        self,
        glyph: str,
        title: str,
        hint: str,
        glyph_object: str = "EmptyGlyph",
        parent: QWidget | None = None,
    ):
        """
        初始化空状态组件。

        @param glyph 圆形标记内的文字（如 Aa、译、词）
        @param title 标题
        @param hint 说明文字
        @param glyph_object 圆形标记样式对象名
        @param parent 父组件
        @author user-lwl
        @date 2026-12-17
        """
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 22, 18, 18)
        layout.setSpacing(8)
        layout.addStretch(1)
        glyph_label = QLabel(glyph)
        glyph_label.setObjectName(glyph_object)
        glyph_label.setAlignment(Qt.AlignCenter)
        glyph_label.setFixedSize(46, 46)
        layout.addWidget(glyph_label, 0, Qt.AlignHCenter)
        layout.addSpacing(4)
        title_label = QLabel(title)
        title_label.setObjectName("EmptyTitle")
        title_label.setAlignment(Qt.AlignCenter)
        title_label.setWordWrap(True)
        layout.addWidget(title_label)
        self.glyph_label = glyph_label
        self.title_label = title_label
        self.hint_label = QLabel(hint)
        self.hint_label.setObjectName("EmptyHint")
        self.hint_label.setAlignment(Qt.AlignCenter)
        self.hint_label.setWordWrap(True)
        self.hint_label.setStyleSheet(f"color:{theme.TEXT_MUTED};")
        layout.addWidget(self.hint_label)
        self.button_row = QVBoxLayout()
        self.button_row.setContentsMargins(0, 8, 0, 0)
        self.button_row.setAlignment(Qt.AlignHCenter)
        layout.addLayout(self.button_row)
        layout.addStretch(1)

    def set_content(self, glyph: str, title: str, hint: str) -> None:
        """
        更新空状态/提示状态的图形标记、标题与说明。

        @param glyph 圆形标记内的文字
        @param title 标题
        @param hint 说明文字
        @author user-lwl
        @date 2026-12-17
        """
        self.glyph_label.setText(glyph)
        self.title_label.setText(title)
        self.hint_label.setText(hint)

    def set_hint(self, text: str) -> None:
        """
        更新提示文字。

        @param text 新的提示文字
        @author user-lwl
        @date 2026-12-17
        """
        self.hint_label.setText(text)
