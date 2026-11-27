"""PySide6 settings window for Phase D.

This module is imported only by ``python -m mystic ui``.  The daemon and the
other CLI commands never import PySide6.
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QListView,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..control import ControlClient
from ..layout import ROWS, key_pos, key_zone
from ..paths import control_endpoint_path, control_token_path, data_dir
from ..presets import PresetError, validate_preset
from .model import (
    builtin_names,
    delete_user_preset,
    duplicate_user_preset,
    reset_all_builtin_presets,
    reset_builtin_preset,
    load_editor_keymap,
    load_editor_presets,
    save_keymap,
    save_user_preset,
)


def _rgb(value: Any) -> list[int]:
    return [int(value[0]), int(value[1]), int(value[2])]


def _button_color(button: QPushButton, color: list[int]) -> None:
    r, g, b = color
    foreground = "#000" if (r * 299 + g * 587 + b * 114) > 150000 else "#fff"
    button.setText(f"#{r:02x}{g:02x}{b:02x}")
    button.setObjectName("colorButton")
    button.setStyleSheet(
        f"QPushButton {{ background: rgb({r}, {g}, {b}); color: {foreground}; "
        "border: 1px solid #71809a; border-radius: 9px; "
        "padding: 8px 10px; }}"
        "QPushButton:hover { border: 1px solid #ffffff; }"
    )


def _preset_palette(preset: dict) -> list[list[int]]:
    colors = preset.get("colors", "rainbow")
    if colors == "rainbow":
        return [[255, 58, 126], [255, 167, 58], [250, 232, 78], [67, 221, 151], [66, 177, 255], [157, 92, 255]]
    if isinstance(colors, list) and colors:
        return [[int(channel) for channel in color] for color in colors]
    base = preset.get("base", [0, 0, 0])
    return [[int(channel) for channel in base]]


def _preset_icon(preset: dict) -> QIcon:
    pixmap = QPixmap(148, 26)
    pixmap.fill(QColor("#0c1427"))
    painter = QPainter(pixmap)
    palette = _preset_palette(preset)
    segment = max(1, pixmap.width() // len(palette))
    for index, color in enumerate(palette):
        painter.fillRect(index * segment, 0, segment + 1, pixmap.height(), QColor(*color))
    painter.end()
    return QIcon(pixmap)


class KeyboardPreview(QWidget):
    """Compact visual preview based on the existing keyboard layout table."""

    def __init__(self, preset: dict | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.preset = preset or {"type": "zones", "colors": [[0, 0, 0]] * 24}
        self.focus_key: str | None = None
        self.setMinimumHeight(178)
        self.setMinimumWidth(330)
        self.setObjectName("keyboardPreview")

    def set_preset(self, preset: dict) -> None:
        self.preset = preset
        self.update()

    def set_focus_key(self, name: str | None) -> None:
        self.focus_key = name.lower() if name else None
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#0f1930"))
        inner = self.rect().adjusted(14, 14, -14, -13)
        painter.setPen(QColor("#29436d"))
        painter.setBrush(QColor("#0b1326"))
        painter.drawRoundedRect(inner, 12, 12)
        painter.setPen(QColor("#8296bb"))
        painter.drawText(inner.adjusted(13, 8, -12, -inner.height() + 30), "LIVE KEYBOARD PREVIEW")

        palette = _preset_palette(self.preset)
        key_area = inner.adjusted(13, 38, -13, -12)
        row_height = max(17.0, (key_area.height() - 10) / len(ROWS))
        for row_index, (_row, keys) in enumerate(ROWS):
            key_width = (key_area.width() - (len(keys) - 1) * 3) / len(keys)
            for key_index, name in enumerate(keys):
                x = key_area.left() + key_index * (key_width + 3)
                y = key_area.top() + row_index * row_height
                color = palette[(row_index * 3 + key_index) % len(palette)]
                key_color = QColor(*color)
                key_color.setAlpha(215 if self.preset.get("type") != "zones" else 235)
                painter.setPen(QColor("#2b4268"))
                painter.setBrush(key_color)
                painter.drawRoundedRect(x, y, key_width, row_height - 3, 3, 3)
                if self.focus_key == name.lower():
                    painter.setPen(QColor("#ffffff"))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawRoundedRect(x - 1, y - 1, key_width + 2, row_height - 1, 4, 4)
        painter.end()


_STYLE_SHEET = """
QMainWindow, QWidget {
    background: #0b1020;
    color: #eef3ff;
    font-size: 10pt;
}
QFrame#sidebar {
    background: #0d1527;
    border-right: 1px solid #1d3153;
}
QWidget#keyboardPreview {
    background: #0f1930;
    border: 1px solid #22395e;
    border-radius: 12px;
}
QFrame#heroCard {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #151c3a, stop:0.58 #121d34, stop:1 #102847);
    border: 1px solid #2b4470;
    border-radius: 16px;
}
QFrame#galleryCard, QFrame#editorCard {
    background: #121d34;
    border: 1px solid #22395e;
    border-radius: 14px;
}
QLabel#heroKicker {
    color: #a78bfa;
    font-size: 8pt;
    font-weight: 700;
    letter-spacing: 1.1px;
}
QLabel#heroTitle {
    color: #ffffff;
    font-size: 18pt;
    font-weight: 650;
}
QLabel#heroMeta {
    color: #a7b8d6;
    font-size: 9pt;
}
QLabel#sectionTitle {
    color: #f2f5ff;
    font-size: 12pt;
    font-weight: 600;
}
QLabel#sectionHint {
    color: #8296b8;
    font-size: 9pt;
}
QWidget#contentArea, QWidget#page {
    background: #0b1020;
}
QLabel#brand {
    color: #f7f8ff;
    font-size: 21pt;
    font-weight: 700;
    letter-spacing: 2px;
}
QLabel#brandSubtitle, QLabel#sidebarSection {
    color: #7187ae;
    font-size: 8pt;
    font-weight: 700;
    letter-spacing: 1.2px;
}
QLabel#pageTitle {
    color: #f7f8ff;
    font-size: 19pt;
    font-weight: 650;
}
QLabel#pageSubtitle, QLabel#cardHint {
    color: #8ea2c5;
}
QLabel#cardTitle {
    color: #f2f5ff;
    font-size: 12pt;
    font-weight: 600;
}
QFrame#card, QGroupBox#card {
    background: #121d34;
    border: 1px solid #22395e;
    border-radius: 14px;
}
QGroupBox#card {
    margin-top: 12px;
    padding: 22px 18px 18px 18px;
}
QGroupBox#card::title {
    subcontrol-origin: margin;
    left: 16px;
    padding: 0 7px;
    color: #f2f5ff;
    font-size: 11pt;
    font-weight: 600;
    background: #121d34;
}
QFrame#statusCard {
    background: #111d35;
    border: 1px solid #263d62;
    border-radius: 10px;
}
QLabel#statusDot {
    background: #fb7185;
    border-radius: 4px;
}
QLabel#statusDot[connected="true"] {
    background: #4ade80;
}
QLabel#statusText {
    color: #c4d1e8;
    font-size: 9pt;
}
QPushButton#navButton {
    text-align: left;
    color: #9aabcd;
    background: transparent;
    border: 1px solid transparent;
    border-radius: 9px;
    padding: 11px 12px;
}
QPushButton#navButton:hover {
    color: #f3f5ff;
    background: #172641;
}
QPushButton#navButton:checked {
    color: #ffffff;
    background: #2b2057;
    border: 1px solid #6947c6;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QListWidget {
    background: #0e182d;
    color: #eef3ff;
    border: 1px solid #2a446d;
    border-radius: 8px;
    padding: 8px 10px;
    selection-background-color: #6141bd;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QListWidget:focus {
    border: 1px solid #8b5cf6;
}
QLineEdit::placeholder { color: #60779f; }
QSlider::groove:horizontal {
    height: 4px;
    background: #213655;
    border-radius: 2px;
}
QSlider::handle:horizontal {
    width: 13px;
    margin: -5px 0;
    background: #a78bfa;
    border: 1px solid #c4b5fd;
    border-radius: 7px;
}
QSlider::sub-page:horizontal { background: #6d46d8; border-radius: 2px; }
QListWidget { padding: 6px; }
QListWidget#presetList {
    background: transparent;
    border: none;
    padding: 4px 0;
}
QListWidget::item {
    padding: 8px 7px;
    margin: 3px;
    border-radius: 8px;
    color: #c1cde2;
}
QListWidget::item:hover { background: #192a47; color: #ffffff; }
QListWidget::item:selected {
    background: #2b2057;
    color: #ffffff;
    border: 1px solid #6947c6;
}
QPushButton {
    min-height: 20px;
    color: #e8efff;
    background: #1a2a46;
    border: 1px solid #31517d;
    border-radius: 8px;
    padding: 8px 12px;
}
QPushButton:hover { background: #243b61; border-color: #5577a9; }
QPushButton:pressed { background: #15233c; }
QPushButton:disabled { color: #5d6d88; background: #131d30; border-color: #1c2b45; }
QPushButton#primaryButton {
    color: #ffffff;
    border: 1px solid #8b5cf6;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #7c3aed, stop:1 #2563eb);
    font-weight: 600;
}
QPushButton#primaryButton:hover { border-color: #c4b5fd; }
QPushButton#secondaryButton { background: #1c2e4d; }
QPushButton#ghostButton { background: transparent; border-color: transparent; color: #91a5c8; }
QPushButton#ghostButton:hover { background: #263a5b; color: #ffffff; }
QPushButton#dangerButton { color: #fecdd3; background: #321d32; border-color: #71334e; }
QPushButton#dangerButton:hover { background: #542239; border-color: #fb7185; }
QLabel#typePill {
    color: #c4b5fd;
    background: #2b2057;
    border: 1px solid #5b42a4;
    border-radius: 10px;
    padding: 4px 9px;
    font-size: 8pt;
    font-weight: 700;
}
QLabel#statusBar {
    color: #8ea2c5;
    padding: 4px 2px;
}
QScrollArea#editorScroll, QWidget#editorHolder { background: transparent; border: none; }
QCheckBox { spacing: 8px; color: #c5d1e7; }
QCheckBox::indicator { width: 16px; height: 16px; }
QCheckBox::indicator:unchecked { background: #0e182d; border: 1px solid #36547e; border-radius: 4px; }
QCheckBox::indicator:checked { background: #7c3aed; border: 1px solid #a78bfa; border-radius: 4px; }
QSplitter::handle { background: #0b1020; width: 12px; }
QToolTip { color: #eef3ff; background: #182946; border: 1px solid #44618d; padding: 5px; }
"""


class ColorButton(QPushButton):
    changed = Signal()

    def __init__(self, color: list[int], parent: QWidget | None = None):
        super().__init__(parent)
        self.color = _rgb(color)
        self.setMinimumWidth(90)
        self.clicked.connect(self.choose)
        _button_color(self, self.color)

    def choose(self) -> None:
        selected = QColorDialog.getColor(QColor(*self.color), self, "Choose color")
        if selected.isValid():
            self.color = [selected.red(), selected.green(), selected.blue()]
            _button_color(self, self.color)
            self.changed.emit()


class ColorListEditor(QWidget):
    changed = Signal()

    def __init__(self, value: Any, *, maximum: int = 13, parent: QWidget | None = None):
        super().__init__(parent)
        self.maximum = maximum
        self.rainbow = QCheckBox("Rainbow")
        self.rainbow.setObjectName("inlineCheck")
        self.rainbow.toggled.connect(self._toggle)
        self.rows = QVBoxLayout()
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.list_widget = QWidget()
        self.list_layout = QVBoxLayout(self.list_widget)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.add_button = QPushButton("Add color")
        self.add_button.setObjectName("secondaryButton")
        self.add_button.clicked.connect(self.add_color)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.rainbow)
        layout.addWidget(self.list_widget)
        layout.addWidget(self.add_button)
        self.set_value(value)

    def _toggle(self, checked: bool) -> None:
        self.list_widget.setEnabled(not checked)
        self.add_button.setEnabled(not checked)
        self.changed.emit()

    def _clear(self) -> None:
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()

    def set_value(self, value: Any) -> None:
        self._clear()
        is_rainbow = value == "rainbow"
        self.rainbow.blockSignals(True)
        self.rainbow.setChecked(is_rainbow)
        self.rainbow.blockSignals(False)
        colors = [[255, 0, 80]] if is_rainbow else (value or [[0, 0, 0]])
        for color in colors[: self.maximum]:
            self._add_row(_rgb(color))
        self._toggle(is_rainbow)

    def _add_row(self, color: list[int]) -> None:
        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        button = ColorButton(color)
        button.changed.connect(self.changed)
        remove = QPushButton("Remove")
        remove.setObjectName("ghostButton")
        remove.clicked.connect(lambda: self._remove_row(row))
        row_layout.addWidget(button)
        row_layout.addWidget(remove)
        self.list_layout.addWidget(row)

    def _remove_row(self, row: QWidget) -> None:
        index = self.list_layout.indexOf(row)
        if index >= 0:
            self.list_layout.takeAt(index)
        row.deleteLater()
        self.changed.emit()

    def add_color(self) -> None:
        if self.list_layout.count() < self.maximum:
            self._add_row([255, 255, 255])
            self.changed.emit()

    def value(self) -> Any:
        if self.rainbow.isChecked():
            return "rainbow"
        colors: list[list[int]] = []
        for index in range(self.list_layout.count()):
            row = self.list_layout.itemAt(index).widget()
            if row is not None:
                button = row.findChild(ColorButton)
                if button is not None:
                    colors.append(list(button.color))
        return colors or [[0, 0, 0]]


class ZoneEditor(QWidget):
    changed = Signal()

    def __init__(self, colors: list[list[int]], parent: QWidget | None = None):
        super().__init__(parent)
        self.buttons: list[ColorButton] = []
        grid = QGridLayout(self)
        grid.setSpacing(8)
        for zone in range(24):
            button = ColorButton(_rgb(colors[zone]), self)
            button.setText(f"Z{zone}")
            button.setMinimumWidth(54)
            button.changed.connect(self.changed)
            self.buttons.append(button)
            grid.addWidget(button, zone // 6, zone % 6)

    def value(self) -> list[list[int]]:
        return [list(button.color) for button in self.buttons]


class ParameterControl(QWidget):
    """Compact slider/value pair that preserves the editor's numeric range."""

    def __init__(self, value: float, minimum: float, maximum: float, *, decimals: int, step: float, parent: QWidget | None = None):
        super().__init__(parent)
        self.decimals = decimals
        self.minimum = minimum
        self.maximum = maximum
        self.integer = decimals == 0
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setMinimumWidth(70)
        self.spin: QDoubleSpinBox | QSpinBox
        if self.integer:
            spin = QSpinBox()
            spin.setRange(int(minimum), int(maximum))
            spin.setSingleStep(max(1, int(step)))
            self.slider.setRange(int(minimum), int(maximum))
        else:
            spin = QDoubleSpinBox()
            spin.setRange(float(minimum), float(maximum))
            spin.setDecimals(decimals)
            spin.setSingleStep(step)
            self.slider.setRange(0, 1000)
        self.spin = spin
        self.spin.setValue(value)
        self._syncing = False
        self.slider.setValue(self._slider_value(value))
        self.slider.valueChanged.connect(self._slider_changed)
        self.spin.valueChanged.connect(self._spin_changed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(self.slider, 1)
        layout.addWidget(self.spin)

    def _slider_value(self, value: float) -> int:
        if self.integer:
            return int(value)
        if self.maximum <= self.minimum:
            return 0
        return round((float(value) - self.minimum) / (self.maximum - self.minimum) * 1000)

    def _value_from_slider(self, value: int) -> float:
        if self.integer:
            return value
        return self.minimum + (self.maximum - self.minimum) * value / 1000

    def _slider_changed(self, value: int) -> None:
        if self._syncing:
            return
        self._syncing = True
        self.spin.setValue(self._value_from_slider(value))
        self._syncing = False

    def _spin_changed(self, value: float) -> None:
        if self._syncing:
            return
        self._syncing = True
        self.slider.setValue(self._slider_value(value))
        self._syncing = False

    def value(self) -> int | float:
        return self.spin.value()


class EditorPanel(QWidget):
    """Editor for one validated preset shape."""

    def __init__(self, preset: dict, parent: QWidget | None = None):
        super().__init__(parent)
        self.original = deepcopy(preset)
        self.fields: dict[str, QWidget] = {}
        self.form = QFormLayout(self)
        self.setObjectName("editorPanel")
        self.form.setContentsMargins(4, 8, 12, 12)
        self.form.setHorizontalSpacing(18)
        self.form.setVerticalSpacing(14)
        kind = preset.get("type")
        if kind == "software" and preset.get("effect") == "reactive":
            kind = "reactive"
        if kind == "hardware":
            self._hardware(preset)
        elif kind == "software":
            self._software(preset)
        elif kind == "zones":
            self._zones(preset)
        elif kind == "reactive":
            self._reactive(preset)
        else:
            self.form.addRow(QLabel("Unsupported preset type"))

    def _combo(self, name: str, values: list[str], current: str) -> QComboBox:
        widget = QComboBox()
        widget.addItems(values)
        if current in values:
            widget.setCurrentText(current)
        self.fields[name] = widget
        return widget

    def _spin(self, name: str, value: int, minimum: int, maximum: int) -> ParameterControl:
        widget = ParameterControl(int(value), minimum, maximum, decimals=0, step=1)
        self.fields[name] = widget
        return widget

    def _double(self, name: str, value: float, minimum: float, maximum: float) -> ParameterControl:
        widget = ParameterControl(float(value), minimum, maximum, decimals=3, step=0.05)
        self.fields[name] = widget
        return widget

    def _colors(self, preset: dict, maximum: int = 13) -> ColorListEditor:
        widget = ColorListEditor(preset.get("colors", "rainbow"), maximum=maximum)
        self.fields["colors"] = widget
        return widget

    def _hardware(self, preset: dict) -> None:
        self.form.addRow("Mode", self._combo("mode", ["static", "breathing", "wave", "dance", "wheel", "bounce"], preset.get("mode", "static")))
        self.form.addRow("Colors", self._colors(preset))
        self.form.addRow("Speed", self._spin("speed", preset.get("speed", 0), 0, 65535))
        self.form.addRow("Direction", self._combo("direction", ["forward", "reverse"], "forward" if preset.get("direction", 1) else "reverse"))

    def _software(self, preset: dict) -> None:
        self.form.addRow("Effect", self._combo("effect", ["sweep", "ripple", "aurora", "pulse"], preset.get("effect", "sweep")))
        self.form.addRow("Colors", self._colors(preset))
        self.form.addRow("Speed", self._double("speed", preset.get("speed", 0.3), 0, 1000))
        self.form.addRow("Floor", self._spin("floor", preset.get("floor", 0), 0, 255))
        self.form.addRow("FPS", self._double("fps", preset.get("fps", 30), 0.1, 30))

    def _reactive(self, preset: dict) -> None:
        self.form.addRow("Style", self._combo("style", ["glow", "shockwave", "bigbang", "heat"], preset.get("style", "glow")))
        self.form.addRow("Colors", self._colors(preset))
        base = ColorButton(_rgb(preset.get("base", [0, 0, 0])))
        self.fields["base"] = base
        self.form.addRow("Base", base)
        for name, default in (("radius", 0.22), ("decay", 0.7), ("speed", 1.3), ("width", 0.3), ("life", 1.1), ("spread", 0.8), ("flash", 0.3)):
            self.form.addRow(name.title(), self._double(name, preset.get(name, default), 0, 1000))
        self.form.addRow("FPS", self._double("fps", preset.get("fps", 30), 0.1, 30))
        self.form.addRow("Floor", self._spin("floor", preset.get("floor", 0), 0, 255))

    def _zones(self, preset: dict) -> None:
        colors = preset.get("colors", [[0, 0, 0]] * 24)
        self.fields["zones"] = ZoneEditor(colors)
        self.form.addRow("24-zone layout", self.fields["zones"])

    def value(self) -> dict:
        original = deepcopy(self.original)
        kind = original.get("type")
        if kind == "hardware":
            original.update({
                "mode": self.fields["mode"].currentText(),
                "colors": self.fields["colors"].value(),
                "speed": self.fields["speed"].value(),
                "direction": 1 if self.fields["direction"].currentText() == "forward" else 0,
            })
        elif kind == "zones":
            original["colors"] = self.fields["zones"].value()
        elif kind == "software" and self.original.get("effect") != "reactive":
            original.update({
                "effect": self.fields["effect"].currentText(),
                "colors": self.fields["colors"].value(),
                "speed": self.fields["speed"].value(),
                "floor": self.fields["floor"].value(),
                "fps": self.fields["fps"].value(),
            })
        else:
            original["type"] = "reactive"
            original.update({
                "style": self.fields["style"].currentText(),
                "colors": self.fields["colors"].value(),
                "base": list(self.fields["base"].color),
                "floor": self.fields["floor"].value(),
                "fps": self.fields["fps"].value(),
            })
            for name in ("radius", "decay", "speed", "width", "life", "spread", "flash"):
                original[name] = self.fields[name].value()
        return validate_preset(original)


class KeyCaptureEdit(QLineEdit):
    captured = Signal(str)

    SPECIAL = {
        Qt.Key.Key_Escape: "esc", Qt.Key.Key_Tab: "tab", Qt.Key.Key_Backspace: "backspace",
        Qt.Key.Key_Return: "enter", Qt.Key.Key_Enter: "enter", Qt.Key.Key_Space: "space",
        Qt.Key.Key_Left: "left", Qt.Key.Key_Right: "right", Qt.Key.Key_Up: "up", Qt.Key.Key_Down: "down",
        Qt.Key.Key_Shift: "shift", Qt.Key.Key_Control: "ctrl", Qt.Key.Key_Alt: "alt",
        Qt.Key.Key_CapsLock: "caps lock", Qt.Key.Key_F1: "f1", Qt.Key.Key_F2: "f2", Qt.Key.Key_F3: "f3",
        Qt.Key.Key_F4: "f4", Qt.Key.Key_F5: "f5", Qt.Key.Key_F6: "f6", Qt.Key.Key_F7: "f7",
        Qt.Key.Key_F8: "f8", Qt.Key.Key_F9: "f9", Qt.Key.Key_F10: "f10", Qt.Key.Key_F11: "f11", Qt.Key.Key_F12: "f12",
    }

    def keyPressEvent(self, event) -> None:
        name = self.SPECIAL.get(event.key())
        if name is None and event.text():
            name = event.text().lower()
        if name is not None:
            self.setText(name)
            self.captured.emit(name)
        event.accept()


class SettingsWindow(QMainWindow):
    def __init__(self, client: ControlClient, root: Path, state: dict, parent: QWidget | None = None):
        super().__init__(parent)
        self.client = client
        self.root = Path(root)
        self.presets_path = self.root / "presets.json"
        self.keymap_path = self.root / "keymap.json"
        self.state_data = state
        self.presets, self.load_errors = load_editor_presets(self.presets_path)
        self.builtins = builtin_names(self.presets_path)
        self.keymap = load_editor_keymap(self.keymap_path)
        self.current_name = state.get("current_preset") if state.get("current_preset") in self.presets else next(iter(self.presets), "")
        self.editor: EditorPanel | None = None
        self.status_label = QLabel()
        self.settings_status_label = QLabel()
        self.tabs: QTabWidget | None = None
        self.page_title = QLabel()
        self.page_subtitle = QLabel()
        self.connection_label = QLabel()
        self.connection_dot = QLabel()
        self.setWindowTitle("MSI Mystic Light Settings")
        self.resize(1120, 760)
        self.setMinimumSize(900, 620)
        self._build()
        self._refresh_list()
        self._select_current()
        if self.load_errors:
            self._status("; ".join(self.load_errors))

    def _build(self) -> None:
        tabs = QTabWidget()
        tabs.addTab(self._preset_tab(), "Presets")
        tabs.addTab(self._settings_tab(), "Calibration & Settings")
        tabs.tabBar().hide()
        self.tabs = tabs

        shell = QWidget()
        shell_layout = QHBoxLayout(shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)
        shell_layout.addWidget(self._sidebar())

        content = QWidget()
        content.setObjectName("contentArea")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(34, 28, 34, 26)
        content_layout.setSpacing(20)
        content_layout.addWidget(self._header())
        content_layout.addWidget(tabs, 1)
        shell_layout.addWidget(content, 1)
        self.setCentralWidget(shell)
        self.setStyleSheet(_STYLE_SHEET)
        self._update_connection_status()
        self._set_page(0)

    def _sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setMinimumWidth(218)
        sidebar.setMaximumWidth(250)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(22, 28, 18, 22)
        layout.setSpacing(8)

        brand = QLabel("MYSTIC\nLIGHT")
        brand.setObjectName("brand")
        brand.setToolTip("MSI Mystic Light")
        layout.addWidget(brand)
        brand_subtitle = QLabel("KEYBOARD CONTROL")
        brand_subtitle.setObjectName("brandSubtitle")
        layout.addWidget(brand_subtitle)
        layout.addSpacing(30)

        section = QLabel("WORKSPACE")
        section.setObjectName("sidebarSection")
        layout.addWidget(section)
        self.nav_presets = self._nav_button("Presets", 0)
        self.nav_settings = self._nav_button("Calibration & Settings", 1)
        layout.addWidget(self.nav_presets)
        layout.addWidget(self.nav_settings)
        layout.addStretch(1)

        status_card = QFrame()
        status_card.setObjectName("statusCard")
        status_layout = QVBoxLayout(status_card)
        status_layout.setContentsMargins(13, 12, 13, 12)
        status_layout.setSpacing(5)
        status_heading = QLabel("DAEMON STATUS")
        status_heading.setObjectName("sidebarSection")
        status_layout.addWidget(status_heading)
        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        self.connection_dot.setObjectName("statusDot")
        self.connection_dot.setFixedSize(9, 9)
        status_row.addWidget(self.connection_dot)
        self.connection_label.setObjectName("statusText")
        status_row.addWidget(self.connection_label)
        status_row.addStretch(1)
        status_layout.addLayout(status_row)
        layout.addWidget(status_card)
        return sidebar

    def _nav_button(self, text: str, page: int) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("navButton")
        button.setCheckable(True)
        button.clicked.connect(lambda _checked=False, index=page: self._set_page(index))
        return button

    def _header(self) -> QWidget:
        header = QWidget()
        layout = QVBoxLayout(header)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        self.page_title.setObjectName("pageTitle")
        self.page_subtitle.setObjectName("pageSubtitle")
        layout.addWidget(self.page_title)
        layout.addWidget(self.page_subtitle)
        return header

    def _set_page(self, index: int) -> None:
        if self.tabs is None:
            return
        self.tabs.setCurrentIndex(index)
        self.nav_presets.setChecked(index == 0)
        self.nav_settings.setChecked(index == 1)
        if index == 0:
            self.page_title.setText("Preset library")
            self.page_subtitle.setText("Choose a look, tune its parameters, and send it to the keyboard.")
        else:
            self.page_title.setText("Calibration & settings")
            self.page_subtitle.setText("Keep the daemon, keyboard mapping, and memory actions in one place.")

    def _update_connection_status(self) -> None:
        connected = bool(self.state_data.get("device_connected"))
        self.connection_label.setText("Keyboard connected" if connected else "Keyboard offline")
        self.connection_dot.setProperty("connected", connected)
        self.connection_dot.style().unpolish(self.connection_dot)
        self.connection_dot.style().polish(self.connection_dot)

    def _preset_tab(self) -> QWidget:
        tab = QWidget()
        tab.setObjectName("page")
        root_layout = QVBoxLayout(tab)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(14)

        hero = QFrame()
        hero.setObjectName("heroCard")
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(22, 18, 22, 18)
        hero_layout.setSpacing(22)
        hero_copy = QVBoxLayout()
        hero_copy.setSpacing(5)
        kicker = QLabel("ACTIVE LIGHTING SCENE")
        kicker.setObjectName("heroKicker")
        self.hero_preset_name = QLabel()
        self.hero_preset_name.setObjectName("heroTitle")
        self.hero_preset_meta = QLabel()
        self.hero_preset_meta.setObjectName("heroMeta")
        hero_copy.addWidget(kicker)
        hero_copy.addWidget(self.hero_preset_name)
        hero_copy.addWidget(self.hero_preset_meta)
        hero_copy.addStretch(1)
        hero_actions = QHBoxLayout()
        self.apply_button = QPushButton("Apply scene")
        self.apply_button.setObjectName("primaryButton")
        self.apply_button.clicked.connect(self._apply)
        self.duplicate_button = QPushButton("Duplicate")
        self.duplicate_button.setObjectName("secondaryButton")
        self.duplicate_button.clicked.connect(self._duplicate)
        self.reset_button = QPushButton("Reset to default")
        self.reset_button.setObjectName("secondaryButton")
        self.reset_button.setToolTip("Restore the selected built-in preset to its factory definition")
        self.reset_button.clicked.connect(self._reset_current_builtin)
        hero_actions.addWidget(self.apply_button)
        hero_actions.addWidget(self.duplicate_button)
        hero_actions.addWidget(self.reset_button)
        hero_copy.addLayout(hero_actions)
        hero_layout.addLayout(hero_copy, 2)
        self.keyboard_preview = KeyboardPreview(self.presets.get(self.current_name, {}))
        hero_layout.addWidget(self.keyboard_preview, 3)
        root_layout.addWidget(hero)

        body = QGridLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setHorizontalSpacing(14)
        body.setVerticalSpacing(14)

        gallery = QFrame()
        gallery.setObjectName("galleryCard")
        gallery_layout = QVBoxLayout(gallery)
        gallery_layout.setContentsMargins(18, 16, 18, 16)
        gallery_layout.setSpacing(10)
        gallery_header = QHBoxLayout()
        gallery_title = QLabel("Preset library")
        gallery_title.setObjectName("sectionTitle")
        gallery_header.addWidget(gallery_title)
        gallery_header.addStretch(1)
        self.delete_button = QPushButton("Delete")
        self.delete_button.setObjectName("dangerButton")
        self.delete_button.clicked.connect(self._delete)
        gallery_header.addWidget(self.delete_button)
        gallery_layout.addLayout(gallery_header)
        gallery_hint = QLabel("Select a scene to edit its existing parameters.")
        gallery_hint.setObjectName("sectionHint")
        gallery_layout.addWidget(gallery_hint)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search presets…")
        self.search.setObjectName("searchField")
        self.search.textChanged.connect(self._refresh_list)
        gallery_layout.addWidget(self.search)
        self.preset_list = QListWidget()
        self.preset_list.setObjectName("presetList")
        self.preset_list.setViewMode(QListView.ViewMode.IconMode)
        self.preset_list.setFlow(QListView.Flow.LeftToRight)
        self.preset_list.setResizeMode(QListView.ResizeMode.Adjust)
        self.preset_list.setGridSize(QSize(158, 82))
        self.preset_list.setIconSize(QSize(148, 26))
        self.preset_list.setSpacing(5)
        self.preset_list.setWordWrap(True)
        self.preset_list.setUniformItemSizes(True)
        self.preset_list.currentItemChanged.connect(self._selection_changed)
        gallery_layout.addWidget(self.preset_list, 1)
        body.addWidget(gallery, 0, 0)

        editor = QFrame()
        editor.setObjectName("editorCard")
        editor_layout = QVBoxLayout(editor)
        editor_layout.setContentsMargins(20, 16, 20, 16)
        editor_layout.setSpacing(11)
        editor_header = QHBoxLayout()
        editor_title = QLabel("Fine tune scene")
        editor_title.setObjectName("sectionTitle")
        editor_header.addWidget(editor_title)
        editor_header.addStretch(1)
        self.editor_type_label = QLabel()
        self.editor_type_label.setObjectName("typePill")
        editor_header.addWidget(self.editor_type_label)
        editor_layout.addLayout(editor_header)
        editor_hint = QLabel("Changes stay local until you save the preset.")
        editor_hint.setObjectName("sectionHint")
        editor_layout.addWidget(editor_hint)
        self.editor_scroll = QScrollArea()
        self.editor_scroll.setObjectName("editorScroll")
        self.editor_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.editor_scroll.setWidgetResizable(True)
        self.editor_holder = QWidget()
        self.editor_holder.setObjectName("editorHolder")
        self.editor_holder.setMinimumWidth(0)
        self.editor_holder.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.editor_layout = QVBoxLayout(self.editor_holder)
        self.editor_layout.setContentsMargins(0, 0, 0, 0)
        self.editor_scroll.setWidget(self.editor_holder)
        editor_layout.addWidget(self.editor_scroll, 1)
        self.save_button = QPushButton("Save changes")
        self.save_button.setObjectName("primaryButton")
        self.save_button.clicked.connect(self._save_editor)
        editor_layout.addWidget(self.save_button)
        body.addWidget(editor, 0, 1)
        body.setColumnStretch(0, 5)
        body.setColumnStretch(1, 4)
        root_layout.addLayout(body, 1)
        root_layout.addWidget(self.status_label)
        self.status_label.setObjectName("statusBar")
        return tab

    def _settings_tab(self) -> QWidget:
        tab = QWidget()
        tab.setObjectName("page")
        layout = QGridLayout(tab)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        settings = QGroupBox("Daemon settings")
        settings.setObjectName("card")
        settings.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        form = QFormLayout(settings)
        daemon_settings = self.state_data.get("settings", {})
        self.autostart = QCheckBox()
        self.autostart.setChecked(bool(daemon_settings.get("autostart", True)))
        self.group_masks = QCheckBox()
        self.group_masks.setChecked(bool(daemon_settings.get("group_masks", True)))
        self.hotkey = QLineEdit(str(daemon_settings.get("hotkey", "ctrl+alt+r")))
        self.source_mode = QComboBox()
        self.source_mode.addItems(["builtin", "all", "device id"])
        source = daemon_settings.get("reactive_source", "builtin")
        self.source_device = QLineEdit()
        if isinstance(source, list):
            self.source_mode.setCurrentText("device id")
            self.source_device.setText(",".join(str(item) for item in source))
        else:
            self.source_mode.setCurrentText(source if source in ("builtin", "all") else "builtin")
        self.source_capture = KeyCaptureEdit()
        self.source_capture.setPlaceholderText("Press a key to choose its device")
        self.source_capture.captured.connect(self._capture_source)
        form.addRow("Start at login", self.autostart)
        form.addRow("Group zone masks", self.group_masks)
        form.addRow("Global hotkey", self.hotkey)
        form.addRow("Reactive source", self.source_mode)
        form.addRow("Device ID", self.source_device)
        form.addRow("Source picker", self.source_capture)
        save_settings_button = QPushButton("Apply daemon settings")
        save_settings_button.setObjectName("primaryButton")
        save_settings_button.clicked.connect(self._save_settings)
        form.addRow("", save_settings_button)

        calibration = QFrame()
        calibration.setObjectName("card")
        calibration.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        calibration_layout = QVBoxLayout(calibration)
        calibration_layout.setContentsMargins(18, 16, 18, 16)
        calibration_layout.setSpacing(10)
        calibration_title = QLabel("Keyboard calibration")
        calibration_title.setObjectName("sectionTitle")
        calibration_hint = QLabel("Capture a key and tune its mapped zone without storing keystrokes.")
        calibration_hint.setObjectName("sectionHint")
        calibration_layout.addWidget(calibration_title)
        calibration_layout.addWidget(calibration_hint)
        self.calibration_preview = KeyboardPreview(self.presets.get(self.current_name, {}))
        self.calibration_preview.setMinimumHeight(188)
        calibration_layout.addWidget(self.calibration_preview)
        calibration_form = QFormLayout()
        calibration_form.setHorizontalSpacing(14)
        calibration_form.setVerticalSpacing(10)
        self.calibration_capture = KeyCaptureEdit()
        self.calibration_capture.setPlaceholderText("Press a key")
        self.calibration_capture.captured.connect(self._capture_key)
        self.calibration_name = QLabel("—")
        self.calibration_position = QLabel("—")
        self.calibration_zone = QSpinBox()
        self.calibration_zone.setRange(0, 23)
        save_keymap_button = QPushButton("Save keymap")
        save_keymap_button.setObjectName("secondaryButton")
        save_keymap_button.clicked.connect(self._save_keymap)
        calibration_form.addRow("Capture", self.calibration_capture)
        calibration_form.addRow("Key", self.calibration_name)
        calibration_form.addRow("Position", self.calibration_position)
        calibration_form.addRow("Zone override", self.calibration_zone)
        calibration_form.addRow("", save_keymap_button)
        calibration_layout.addLayout(calibration_form)

        save_group = QFrame()
        save_group.setObjectName("card")
        save_layout = QHBoxLayout(save_group)
        save_layout.setContentsMargins(18, 14, 18, 14)
        save_title = QLabel("Keyboard memory")
        save_title.setObjectName("sectionTitle")
        save_hint = QLabel("Explicit confirmation required")
        save_hint.setObjectName("sectionHint")
        self.save_name = QComboBox()
        self.save_name.addItems([name for name, preset in self.presets.items() if preset.get("type") == "hardware"])
        save_button = QPushButton("Save selected hardware preset to keyboard")
        save_button.setObjectName("dangerButton")
        save_button.clicked.connect(self._save_to_keyboard)
        save_layout.addWidget(save_title)
        save_layout.addWidget(save_hint)
        save_layout.addStretch(1)
        save_layout.addWidget(self.save_name)
        save_layout.addWidget(save_button)

        management = QFrame()
        management.setObjectName("card")
        management_layout = QHBoxLayout(management)
        management_layout.setContentsMargins(18, 13, 18, 13)
        management_layout.setSpacing(10)
        management_title = QLabel("Preset management")
        management_title.setObjectName("sectionTitle")
        management_hint = QLabel("Reset built-ins only · custom presets are kept")
        management_hint.setObjectName("sectionHint")
        self.reset_all_button = QPushButton("Reset all built-in presets")
        self.reset_all_button.setObjectName("dangerButton")
        self.reset_all_button.setToolTip("Restore every built-in preset without deleting custom presets")
        self.reset_all_button.clicked.connect(self._reset_all_builtins)
        self.settings_status_label.setObjectName("statusBar")
        management_layout.addWidget(management_title)
        management_layout.addWidget(management_hint)
        management_layout.addStretch(1)
        management_layout.addWidget(self.settings_status_label)
        management_layout.addWidget(self.reset_all_button)
        layout.addWidget(settings, 0, 0, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(calibration, 0, 1, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(save_group, 1, 0, 1, 2)
        layout.addWidget(management, 2, 0, 1, 2)
        layout.setColumnStretch(0, 1)
        layout.setColumnStretch(1, 1)
        layout.setRowStretch(3, 1)
        return tab

    def _status(self, message: str) -> None:
        self.status_label.setText(message)
        self.settings_status_label.setText(message)

    def _error(self, message: str) -> None:
        self._status(message)
        QMessageBox.critical(self, "Mystic Light", message)

    def _request(self, command: str, args: dict | None = None):
        try:
            return self.client.request(command, args or {})
        except Exception as exc:
            self._error(str(exc))
            return None

    def _refresh_list(self) -> None:
        if not hasattr(self, "preset_list"):
            return
        selected = self.current_name
        query = self.search.text().lower()
        self.preset_list.blockSignals(True)
        self.preset_list.clear()
        for name in self.presets:
            if query in name.lower():
                preset = self.presets[name]
                kind = preset.get("type", "unknown")
                if kind == "software" and preset.get("effect") == "reactive":
                    kind = "reactive"
                item = QListWidgetItem(f"{name}\n{str(kind).title()}")
                item.setData(Qt.ItemDataRole.UserRole, name)
                item.setIcon(_preset_icon(preset))
                item.setToolTip(f"{name} · {str(kind).title()}")
                self.preset_list.addItem(item)
        self.preset_list.blockSignals(False)
        for index in range(self.preset_list.count()):
            if self.preset_list.item(index).data(Qt.ItemDataRole.UserRole) == selected:
                self.preset_list.setCurrentRow(index)
                return

    def _select_current(self) -> None:
        for index in range(self.preset_list.count()):
            if self.preset_list.item(index).data(Qt.ItemDataRole.UserRole) == self.current_name:
                self.preset_list.setCurrentRow(index)
                return
        if self.preset_list.count():
            self.preset_list.setCurrentRow(0)

    def _selection_changed(self, current: QListWidgetItem | None, _previous: QListWidgetItem | None) -> None:
        if current is None:
            return
        self.current_name = current.data(Qt.ItemDataRole.UserRole)
        self._set_editor(self.presets[self.current_name])

    def _set_editor(self, preset: dict) -> None:
        if self.editor is not None:
            self.editor.deleteLater()
        self.editor = EditorPanel(preset)
        self.editor_layout.addWidget(self.editor)
        kind = preset.get("type", "unknown")
        if kind == "software" and preset.get("effect") == "reactive":
            kind = "reactive"
        self.editor_type_label.setText(str(kind).upper())
        self.hero_preset_name.setText(self.current_name)
        origin = "Built-in" if self.current_name in self.builtins else "Custom"
        self.hero_preset_meta.setText(f"{origin} scene  ·  {str(kind).title()} effect")
        self.keyboard_preview.set_preset(preset)
        self.reset_button.setEnabled(self.current_name in self.builtins)
        if self.current_name not in self.builtins:
            self.reset_button.setToolTip("Reset to default is available for built-in presets only")
        if hasattr(self, "calibration_preview"):
            self.calibration_preview.set_preset(preset)

    def _reload_editor_presets(self) -> None:
        self.presets, self.load_errors = load_editor_presets(self.presets_path)
        self.builtins = builtin_names(self.presets_path)
        if self.current_name not in self.presets:
            self.current_name = next(iter(self.presets), "")
        self._refresh_list()
        self._select_current()
        if self.current_name:
            self._set_editor(self.presets[self.current_name])

    def _reset_current_builtin(self) -> None:
        if self.current_name not in self.builtins:
            return
        answer = QMessageBox.question(
            self,
            "Reset built-in preset",
            f"Restore {self.current_name} to its original factory defaults?\n\nYour saved changes to this preset will be discarded.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            reset_builtin_preset(self.presets_path, self.current_name)
            self._reload_editor_presets()
            self._request("reload_presets")
            result = self._request("apply", {"name": self.current_name})
            if result is not None:
                self._status(f"Reset and applied {self.current_name}")
        except (OSError, ValueError, KeyError, PresetError) as exc:
            self._error(str(exc))

    def _reset_all_builtins(self) -> None:
        answer = QMessageBox.question(
            self,
            "Reset all built-in presets",
            "Restore every built-in preset to its original factory defaults?\n\nCustom presets will be kept. Saved changes to built-in presets will be discarded.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            reset_all_builtin_presets(self.presets_path)
            self._reload_editor_presets()
            self._request("reload_presets")
            if self.current_name in self.builtins:
                self._request("apply", {"name": self.current_name})
            self._status("Reset all built-in presets; custom presets were kept")
        except (OSError, ValueError, PresetError) as exc:
            self._error(str(exc))

    def _apply(self) -> None:
        if self.current_name:
            result = self._request("apply", {"name": self.current_name})
            if result is not None:
                self._status(f"Applied {self.current_name}")

    def _save_editor(self) -> None:
        if not self.current_name or self.editor is None:
            return
        try:
            preset = self.editor.value()
            save_user_preset(self.presets_path, self.current_name, preset)
            self._request("reload_presets")
            self._reload_editor_presets()
            self._status(f"Saved {self.current_name}")
        except (OSError, ValueError, PresetError) as exc:
            self._error(str(exc))

    def _duplicate(self) -> None:
        if not self.current_name:
            return
        name, accepted = QInputDialog.getText(self, "Duplicate preset", "New preset name:")
        if not accepted or not name.strip():
            return
        try:
            duplicate_user_preset(self.presets_path, self.current_name, name.strip(), self.presets)
            self.presets, self.load_errors = load_editor_presets(self.presets_path)
            self.current_name = name.strip()
            self._refresh_list()
            self._select_current()
            self._request("reload_presets")
        except (OSError, ValueError, PresetError) as exc:
            self._error(str(exc))

    def _delete(self) -> None:
        if not self.current_name:
            return
        if self.current_name in self.builtins:
            self._error("Built-in presets cannot be deleted")
            return
        answer = QMessageBox.question(self, "Delete preset", f"Delete {self.current_name}?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            delete_user_preset(self.presets_path, self.current_name, builtins=self.builtins)
            self.presets, self.load_errors = load_editor_presets(self.presets_path)
            self.current_name = next(iter(self.presets), "")
            self._refresh_list()
            self._select_current()
            self._request("reload_presets")
        except (OSError, ValueError, PresetError, PermissionError) as exc:
            self._error(str(exc))

    def _capture_source(self, _name: str) -> None:
        result = self._request("list_keyboards")
        devices = result.get("devices", []) if isinstance(result, dict) else []
        if devices:
            self.source_mode.setCurrentText("device id")
            self.source_device.setText(str(devices[-1]))
            self._status(f"Selected device {devices[-1]}")
        else:
            self._status("No Raw Input device has been detected yet")

    def _save_settings(self) -> None:
        if self.source_mode.currentText() == "device id":
            ids = [value.strip() for value in self.source_device.text().split(",") if value.strip()]
            if not ids:
                self._error("Enter a device ID or choose builtin/all")
                return
            source: Any = ids
        else:
            source = self.source_mode.currentText()
        values = {
            "autostart": self.autostart.isChecked(),
            "group_masks": self.group_masks.isChecked(),
            "hotkey": self.hotkey.text().strip(),
            "reactive_source": source,
        }
        for key, value in values.items():
            if self._request("set_setting", {"key": key, "value": value}) is None:
                return
        self._status("Daemon settings saved")

    def _capture_key(self, name: str) -> None:
        self.calibration_name.setText(name)
        self.calibration_preview.set_focus_key(name)
        position = key_pos(name, overrides=self.keymap)
        zone = key_zone(name, overrides=self.keymap)
        if position is None or zone is None:
            self.calibration_position.setText("unknown")
            return
        self.calibration_position.setText(f"({position[0]:.4f}, {position[1]:.4f})")
        self.calibration_zone.setValue(self.keymap.get(name, zone))

    def _save_keymap(self) -> None:
        name = self.calibration_name.text()
        if not name or name == "—":
            self._error("Press a key before saving a keymap override")
            return
        self.keymap[name.lower()] = self.calibration_zone.value()
        try:
            save_keymap(self.keymap_path, self.keymap)
            self._status(f"Saved keymap override for {name}")
        except (OSError, ValueError) as exc:
            self._error(str(exc))

    def _save_to_keyboard(self) -> None:
        name = self.save_name.currentText()
        if not name:
            return
        answer = QMessageBox.question(
            self,
            "Confirm keyboard memory write",
            "This writes the selected hardware preset to non-volatile keyboard memory. Continue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        result = self._request("save_to_keyboard", {"name": name, "confirm": True})
        if result is not None:
            self._status(f"Saved {name} to keyboard memory")


def run_ui(*, root: Path | None = None, client_factory=None) -> int:
    root = Path(root) if root is not None else data_dir()
    client_type = client_factory or ControlClient
    client = client_type(control_token_path() if root == data_dir() else root / "control_token", control_endpoint_path() if root == data_dir() else root / "control_endpoint.json")
    app = QApplication.instance() or QApplication([])
    try:
        state = client.request("state")
    except Exception as exc:
        QMessageBox.critical(None, "Mystic Light", f"Could not connect to the daemon: {exc}")
        return 1
    window = SettingsWindow(client, root, state)
    window.show()
    return app.exec()
