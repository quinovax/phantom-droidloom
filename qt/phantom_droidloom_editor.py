#!/usr/bin/env python3
"""phantom-droidloom overlay editor (Qt 6).

A frameless, translucent overlay that sits on top of the running game. Qt is
used on purpose: KDE Plasma draws its own window decorations and shadows
through GTK, and a translucent GTK window fights the compositor. A Qt window
with WA_TranslucentBackground is what Plasma expects.

The interaction model is the one key2touch users know:

  * a thin tool bar on top, the game fills the rest of the screen
  * one panel on the right, visible only when a control is selected
  * clicking the game places a control and immediately starts binding
  * pressing a physical key binds it right away
  * a key drives at most one control; binding it elsewhere unbinds it there
  * a half-built control is rolled back when you leave it

The interface is bilingual: press the language button in the tool bar, or set
PHANTOM_LANG=zh|en in the environment.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QImage,
    QKeySequence,
    QPainter,
    QPen,
)
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

PROFILE_DIR = (
    Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    / "phantom-droidloom"
    / "profiles"
)
UPSTREAM_DIR = (
    Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    / "phantom"
    / "profiles"
)

TAP_R = 0.025
JOY_R = 0.075
LOOK_R = 0.16
SKILL_R = 0.10

KINDS = ("tap", "toggle_tap", "joystick", "look", "skill")
KIND_TEXT = {"tap": "button", "toggle_tap": "toggle", "joystick": "stick", "look": "aim", "skill": "skill"}
DIRECTIONS = ("up", "left", "down", "right")
ARROW = {"up": "\u2191", "down": "\u2193", "left": "\u2190", "right": "\u2192"}

TEXT = {
    "zh": {
        "select": "选择",
        "button": "按钮",
        "toggle": "开关",
        "stick": "摇杆",
        "aim": "视角",
        "skill": "技能",
        "save": "保存",
        "export": "导出",
        "delete": "删除",
        "kind": "类型",
        "binding": "绑定",
        "position": "位置",
        "size": "大小",
        "press_key": "按键绑定",
        "waiting": "请按键…",
        "not_bound": "未绑定",
        "bind_all": "依次绑定 ↑ ← ↓ →",
        "aim_no_key": "视角区域不需要按键",
        "no_selection": "点选控件，或在工具条选一个工具后点击画面放置",
        "saved": "已保存 %s.json",
        "exported": "已导出到 %s",
        "save_failed": "保存失败：%s",
        "export_failed": "导出失败：%s",
        "controls": "%d 个控件",
        "lang": "EN",
    },
    "en": {
        "select": "select",
        "button": "button",
        "toggle": "toggle",
        "stick": "stick",
        "aim": "aim",
        "skill": "skill",
        "save": "save",
        "export": "export",
        "delete": "delete",
        "kind": "Kind",
        "binding": "Binding",
        "position": "position",
        "size": "size",
        "press_key": "press a key",
        "waiting": "press a key\u2026",
        "not_bound": "not bound",
        "bind_all": "bind \u2191 \u2190 \u2193 \u2192 in order",
        "aim_no_key": "aim areas need no key",
        "no_selection": "Select a control, or pick a tool and click the canvas",
        "saved": "saved %s.json",
        "exported": "exported to %s",
        "save_failed": "cannot save: %s",
        "export_failed": "export failed: %s",
        "controls": "%d control%s",
        "lang": "中文",
    },
}


class Texts:
    def __init__(self):
        language = os.environ.get("PHANTOM_LANG", "").lower()
        self.language = language if language in TEXT else "en"

    def toggle(self):
        self.language = "en" if self.language == "zh" else "zh"

    def __call__(self, key, *args):
        template = TEXT[self.language][key]
        return template % args if args else template

    def controls(self, count):
        if self.language == "zh":
            return "%d 个控件" % count
        return "%d control%s" % (count, "" if count == 1 else "s")

    @property
    def kind(self):
        return {kind: TEXT[self.language][KIND_TEXT[kind]] for kind in KINDS}


def default_radius(kind):
    return {
        "tap": TAP_R,
        "toggle_tap": TAP_R,
        "joystick": JOY_R,
        "look": LOOK_R,
        "skill": SKILL_R,
    }[kind]


class Model:
    """The profile and the editing operations, with no Qt inside."""

    def __init__(self, profile):
        self.profile = profile
        self.selected = None
        self.binding = None  # (index, direction or None, sequence)
        self.binding_fresh = False
        self.session = {}  # index -> original dict (None when newly created)
        self._next_id = 1

    @staticmethod
    def load(path, name, screen):
        if path.is_file():
            try:
                data = json.loads(path.read_text())
                data.setdefault("name", name)
                data.setdefault("version", 1)
                data.setdefault("points", [])
                data.setdefault(
                    "screen", {"width": screen[0], "height": screen[1]}
                )
                return Model(data)
            except (OSError, ValueError):
                pass
        return Model(
            {
                "name": name,
                "version": 1,
                "screen": {"width": screen[0], "height": screen[1]},
                "points": [],
            }
        )

    def save(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self.profile, indent=2, ensure_ascii=False) + "\n"
        )

    def place(self, kind, x, y):
        point = {
            "id": "point%d" % self._next_id,
            "type": kind,
            "x": round(x, 6),
            "y": round(y, 6),
            "r": default_radius(kind),
        }
        self._next_id += 1
        if kind == "joystick":
            point["keys"] = {direction: None for direction in DIRECTIONS}
        elif kind == "look":
            point["sens"] = 1.0
        self.profile["points"].append(point)
        index = len(self.profile["points"]) - 1
        self.session[index] = None
        return index

    def point(self, index):
        if index is None or index < 0 or index >= len(self.profile["points"]):
            return None
        return self.profile["points"][index]

    def start_binding(self, index, direction=None, sequence=False):
        self.binding = (index, direction, sequence)
        self.binding_fresh = self.session.get(index, "missing") is None
        self.selected = index

    def cancel_binding(self):
        if self.binding is not None:
            index = self.binding[0]
            if self.binding_fresh and self._incomplete(self.point(index)):
                self._rollback(index)
        self.binding = None
        self.binding_fresh = False

    @staticmethod
    def _incomplete(point):
        if point is None:
            return False
        kind = point["type"]
        if kind == "joystick":
            keys = point.get("keys") or {}
            return not all(keys.get(direction) for direction in DIRECTIONS)
        if kind in ("tap", "toggle_tap", "skill"):
            return not point.get("key")
        return False

    def _rollback(self, index):
        original = self.session.pop(index, "missing")
        if original == "missing":
            return
        if original is None:
            self.profile["points"].pop(index)
            self.session = {
                (i - 1 if i > index else i): value
                for i, value in self.session.items()
            }
            self.selected = None
            self.binding = None
        else:
            self.profile["points"][index] = original

    def steal(self, key, keep):
        for index, point in enumerate(self.profile["points"]):
            if index == keep:
                continue
            if point.get("key") == key:
                point["key"] = None
            keys = point.get("keys")
            if keys:
                for direction in DIRECTIONS:
                    if keys.get(direction) == key:
                        keys[direction] = None

    def bind(self, key):
        if self.binding is None:
            return False
        index, direction, sequence = self.binding
        point = self.point(index)
        if point is None:
            self.binding = None
            return False
        self.steal(key, index)
        if direction is None:
            point["key"] = key
            self.binding = None
            self.binding_fresh = False
            return True
        point.setdefault("keys", {})[direction] = key
        following = DIRECTIONS.index(direction) + 1
        if sequence and following < len(DIRECTIONS):
            self.binding = (index, DIRECTIONS[following], True)
            self.binding_fresh = self.session.get(index, "missing") is None
        else:
            self.binding = None
            self.binding_fresh = False
        return True

    def convert(self, index, kind):
        point = self.point(index)
        if point is None or point["type"] == kind:
            return
        point["type"] = kind
        point["r"] = default_radius(kind)
        point["key"] = None
        point.pop("sens", None)
        if kind == "joystick":
            point["keys"] = {direction: None for direction in DIRECTIONS}
        else:
            point.pop("keys", None)
        if kind == "look":
            point["sens"] = 1.0

    def remove(self, index):
        if index is None or index < 0 or index >= len(self.profile["points"]):
            return
        self.profile["points"].pop(index)
        self.session = {
            (i - 1 if i > index else i): value
            for i, value in self.session.items()
        }
        self.selected = None
        self.binding = None

    def hit(self, x, y):
        best = None
        for index, point in enumerate(self.profile["points"]):
            dx = point["x"] - x
            dy = point["y"] - y
            distance = (dx * dx + dy * dy) ** 0.5
            if distance <= point.get("r", TAP_R) and (
                best is None or distance < best[1]
            ):
                best = (index, distance)
        return best[0] if best else None

    def label(self, point):
        kind = point["type"]
        if kind == "joystick":
            keys = point.get("keys") or {}
            return " ".join(
                (keys.get(direction) or "?") for direction in DIRECTIONS
            )
        if kind == "look":
            return "aim"
        return point.get("key") or "?"

class Canvas(QWidget):
    """Paints the controls and turns mouse input into editing operations."""

    def __init__(self, model, texts, background, parent=None):
        super().__init__(parent)
        self.model = model
        self.texts = texts
        self.background = background
        self.tool = None
        self.drag_index = None
        self.drag_origin = None
        self.changed = lambda: None
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_NoSystemBackground)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)

        if self.background is not None:
            painter.drawImage(self.rect(), self.background)

        width = max(self.width(), 1)
        height = max(self.height(), 1)

        for index, point in enumerate(self.model.profile["points"]):
            cx = point["x"] * width
            cy = point["y"] * height
            radius = max(point.get("r", TAP_R) * height, 4.0)
            selected = index == self.model.selected
            binding = (
                self.model.binding is not None
                and self.model.binding[0] == index
            )

            if binding:
                ring = QColor(61, 212, 133, 240)
            elif selected:
                ring = QColor(250, 191, 64, 240)
            else:
                ring = QColor(107, 168, 240, 220)

            painter.setBrush(QBrush(QColor(20, 22, 28, 90)))
            painter.setPen(QPen(ring, 2.0))
            painter.drawEllipse(QPointF(cx, cy), radius, radius)

            if binding:
                painter.setBrush(Qt.NoBrush)
                painter.setPen(QPen(QColor(61, 212, 133, 140), 2.0))
                painter.drawEllipse(
                    QPointF(cx, cy), radius + 6.0, radius + 6.0
                )

            text = self.model.label(point)
            font = QFont()
            font.setPixelSize(14)
            font.setBold(binding)
            painter.setFont(font)
            metrics = painter.fontMetrics()
            text_width = metrics.horizontalAdvance(text)
            painter.setPen(QPen(QColor(255, 255, 255, 245)))
            painter.drawText(
                QPointF(cx - text_width / 2.0, cy - radius - 8.0),
                text,
            )

        painter.end()

    def _normalized(self, position):
        width = max(self.width(), 1)
        height = max(self.height(), 1)
        return position.x() / width, position.y() / height

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        nx, ny = self._normalized(event.position())
        if self.tool is not None:
            index = self.model.place(self.tool, nx, ny)
            if self.tool == "joystick":
                self.model.start_binding(index, DIRECTIONS[0], sequence=True)
            elif self.tool != "look":
                self.model.start_binding(index, None, sequence=False)
            self.changed()
            return
        index = self.model.hit(nx, ny)
        self.model.selected = index
        if index is not None:
            point = self.model.point(index)
            self.drag_index = index
            self.drag_origin = (point["x"], point["y"])
        self.changed()

    def mouseMoveEvent(self, event):
        if self.drag_index is None or not (event.buttons() & Qt.LeftButton):
            return
        point = self.model.point(self.drag_index)
        if point is None or self.drag_origin is None:
            return
        width = max(self.width(), 1)
        height = max(self.height(), 1)
        x0, y0 = self.drag_origin
        point["x"] = round(
            min(max(x0 + event.position().x() / width, 0.0), 1.0), 6
        )
        point["y"] = round(
            min(max(y0 + event.position().y() / height, 0.0), 1.0), 6
        )
        self.changed()
        self.update()

    def mouseReleaseEvent(self, _event):
        self.drag_index = None
        self.drag_origin = None

    def wheelEvent(self, event):
        index = self.model.selected
        point = self.model.point(index)
        if point is None:
            return
        step = 0.005 if event.angleDelta().y() > 0 else -0.005
        point["r"] = round(
            min(max(point.get("r", TAP_R) + step, 0.005), 0.4), 5
        )
        self.changed()
        self.update()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.model.cancel_binding()
            self.changed()
            return
        if self.model.binding is None:
            super().keyPressEvent(event)
            return
        name = binding_name(event)
        if name is None:
            super().keyPressEvent(event)
            return
        self.model.bind(name)
        self.changed()


def binding_name(event):
    named = {
        Qt.Key_Space: "Space",
        Qt.Key_Return: "Enter",
        Qt.Key_Enter: "Enter",
        Qt.Key_Tab: "Tab",
        Qt.Key_Backspace: "Backspace",
        Qt.Key_Delete: "Delete",
        Qt.Key_Up: "Up",
        Qt.Key_Down: "Down",
        Qt.Key_Left: "Left",
        Qt.Key_Right: "Right",
    }
    for number in range(1, 11):
        named[getattr(Qt, "Key_F%d" % number)] = "F%d" % number

    key = event.key()
    text = event.text()
    if key in named:
        base = named[key]
    elif len(text) == 1 and text.isprintable() and text != " ":
        base = text.upper()
    else:
        return None

    modifiers = []
    if event.modifiers() & Qt.ControlModifier:
        modifiers.append("LeftCtrl")
    if event.modifiers() & Qt.AltModifier:
        modifiers.append("LeftAlt")
    if event.modifiers() & Qt.ShiftModifier and len(base) > 1:
        modifiers.append("LeftShift")
    return "+".join(modifiers + [base])


class Panel(QFrame):
    """The right-hand inspector, rebuilt whenever the selection changes."""

    def __init__(self, model, texts, actions, parent=None):
        super().__init__(parent)
        self.model = model
        self.texts = texts
        self.actions = actions
        self.setObjectName("panel")
        self.setStyleSheet(
            "#panel { background: rgba(27,27,32,235); border-radius: 12px; }"
            "QLabel { color: #f2f2f5; }"
            "QPushButton { background: rgba(255,255,255,24); color: #f2f2f5;"
            "              border: 1px solid rgba(255,255,255,40);"
            "              border-radius: 6px; padding: 5px 8px; }"
            "QPushButton:hover { background: rgba(255,255,255,46); }"
            "QPushButton:checked { background: #3d6fd4; border-color: #5b8ef0; }"
            "QPushButton#wait { background: #2e7d32; border-color: #4caf50; }"
            "QPushButton#danger { background: #7d2e2e; border-color: #c0392b; }"
        )
        self.setFixedWidth(290)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(9)
        self.layout_box = layout
        self.hide()

    def rebuild(self, index):
        while self.layout_box.count():
            item = self.layout_box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        point = self.model.point(index)
        if point is None:
            self.hide()
            return

        title = QLabel()
        title.setText("<b>%s</b>" % point["id"])
        self.layout_box.addWidget(title)

        kinds = QHBoxLayout()
        group = QButtonGroup(self)
        group.setExclusive(True)
        for kind in KINDS:
            button = QPushButton(self.texts.kind[kind])
            button.setCheckable(True)
            button.setChecked(point["type"] == kind)
            button.clicked.connect(
                lambda _checked=False, kind=kind, index=index:
                self.actions["convert"](index, kind)
            )
            group.addButton(button)
            kinds.addWidget(button)
        self.layout_box.addLayout(kinds)

        self.layout_box.addWidget(self._binding_widget(index, point))

        position = QLabel("x %.4f   y %.4f" % (point["x"], point["y"]))
        self.layout_box.addWidget(position)

        size = QSlider(Qt.Horizontal)
        size.setMinimum(5)
        size.setMaximum(400)
        size.setValue(int(point.get("r", TAP_R) * 1000))
        size.valueChanged.connect(
            lambda value, index=index: self.actions["size"](index, value / 1000.0)
        )
        self.layout_box.addWidget(QLabel(self.texts("size")))
        self.layout_box.addWidget(size)

        remove = QPushButton(self.texts("delete"))
        remove.setObjectName("danger")
        remove.clicked.connect(
            lambda _checked=False, index=index: self.actions["delete"](index)
        )
        self.layout_box.addWidget(remove)

        self.show()

    def _binding_widget(self, index, point):
        holder = QWidget()
        box = QVBoxLayout(holder)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)

        if point["type"] == "joystick":
            grid = QWidget()
            grid_layout = QVBoxLayout(grid)
            grid_layout.setContentsMargins(0, 0, 0, 0)
            keys = point.get("keys") or {}
            for row in (("up",), ("left", "down", "right")):
                line = QHBoxLayout()
                for direction in row:
                    binding = (
                        self.model.binding is not None
                        and self.model.binding[0] == index
                        and self.model.binding[1] == direction
                    )
                    label = (
                        self.texts("waiting")
                        if binding
                        else "%s %s" % (ARROW[direction], keys.get(direction) or "?")
                    )
                    button = QPushButton(label)
                    if binding:
                        button.setObjectName("wait")
                    button.clicked.connect(
                        lambda _checked=False, index=index, direction=direction:
                        self.actions["bind"](index, direction, False)
                    )
                    line.addWidget(button)
                grid_layout.addLayout(line)
            box.addWidget(grid)

            sequence = QPushButton(self.texts("bind_all"))
            sequence.clicked.connect(
                lambda _checked=False, index=index:
                self.actions["bind"](index, DIRECTIONS[0], True)
            )
            box.addWidget(sequence)
            return holder

        if point["type"] == "look":
            box.addWidget(QLabel(self.texts("aim_no_key")))
            return holder

        binding = self.model.binding is not None and self.model.binding[0] == index
        current = (
            self.texts("waiting")
            if binding
            else (point.get("key") or self.texts("not_bound"))
        )
        button = QPushButton(self.texts("press_key") + "  (" + current + ")")
        if binding:
            button.setObjectName("wait")
        button.clicked.connect(
            lambda _checked=False, index=index: self.actions["bind"](index, None, False)
        )
        box.addWidget(button)
        return holder


class Editor(QWidget):
    """The overlay window: tool bar, canvas, inspector."""

    def __init__(self, name, screenshot, screen, texts):
        super().__init__()
        self.name = name
        self.texts = texts
        self.screen_size = screen

        self.setWindowTitle("phantom-droidloom editor")
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setStyleSheet("background: transparent;")

        self.model = Model.load(
            PROFILE_DIR / (name + ".json"), name, screen
        )

        background = None
        if screenshot and Path(screenshot).is_file():
            image = QImage(str(Path(screenshot).resolve()))
            if not image.isNull():
                background = image
        self.canvas = Canvas(self.model, texts, background, self)
        self.canvas.changed = self.refresh_panel

        self.panel = Panel(
            self.model,
            texts,
            {
                "convert": self.on_convert,
                "bind": self.on_bind,
                "size": self.on_size,
                "delete": self.on_delete,
            },
            self.canvas,
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self.build_toolbar())
        root.addWidget(self.canvas, 1)

        self.toast = QLabel("", self)
        self.toast.setStyleSheet(
            "background: rgba(0,0,0,220); color: white;"
            "border-radius: 8px; padding: 8px 16px;"
        )
        self.toast.hide()

        self.refresh_panel()
        self.resize(screen[0], screen[1])

    # -- chrome --------------------------------------------------------

    def build_toolbar(self):
        bar = QFrame()
        bar.setStyleSheet(
            "QFrame#bar { background: rgba(27,27,32,238);"
            "             border-radius: 0 0 12px 12px; }"
            "QLabel { color: #f2f2f5; }"
            "QPushButton { background: rgba(255,255,255,22); color: #f2f2f5;"
            "              border: 1px solid rgba(255,255,255,38);"
            "              border-radius: 6px; padding: 6px 11px; }"
            "QPushButton:hover { background: rgba(255,255,255,44); }"
            "QPushButton:checked { background: #3d6fd4; border-color: #5b8ef0; }"
        )
        bar.setObjectName("bar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(6)

        title = QLabel("<b>%s</b>" % self.name)
        layout.addWidget(title)
        layout.addSpacing(8)

        self.tool_buttons = {}
        group = QButtonGroup(self)
        group.setExclusive(True)
        for kind in ("select",) + KINDS:
            label = self.texts("select") if kind == "select" else self.texts.kind[kind]
            button = QPushButton(label)
            button.setCheckable(True)
            button.setChecked(kind == "select")
            button.clicked.connect(
                lambda _checked=False, kind=kind: self.on_tool(kind)
            )
            group.addButton(button)
            layout.addWidget(button)
            self.tool_buttons[kind] = button

        layout.addSpacing(8)
        save = QPushButton(self.texts("save"))
        save.clicked.connect(self.on_save)
        layout.addWidget(save)

        export = QPushButton(self.texts("export"))
        export.clicked.connect(self.on_export)
        layout.addWidget(export)

        layout.addStretch(1)

        self.counter = QLabel("")
        layout.addWidget(self.counter)

        language = QPushButton(self.texts("lang"))
        language.clicked.connect(self.on_language)
        layout.addWidget(language)
        return bar

    # -- operations ----------------------------------------------------

    def on_tool(self, kind):
        self.canvas.tool = None if kind == "select" else kind
        if self.canvas.tool is None:
            self.model.cancel_binding()
            self.refresh_panel()
            self.canvas.update()

    def on_convert(self, index, kind):
        self.model.convert(index, kind)
        self.refresh_panel()
        self.canvas.update()

    def on_bind(self, index, direction, sequence):
        self.model.start_binding(index, direction, sequence)
        self.refresh_panel()
        self.canvas.update()
        self.canvas.setFocus()

    def on_size(self, index, radius):
        point = self.model.point(index)
        if point is not None:
            point["r"] = round(radius, 5)
            self.canvas.update()

    def on_delete(self, index):
        self.model.remove(index)
        self.refresh_panel()
        self.canvas.update()

    def refresh_panel(self):
        count = len(self.model.profile["points"])
        self.counter.setText(self.texts.controls(count))
        index = self.model.selected
        point = self.model.point(index)
        self.panel.rebuild(index)
        if point is not None:
            self.panel.move(
                self.canvas.x() + 18
                if point["x"] > 0.55
                else self.canvas.x() + self.canvas.width() - self.panel.width() - 18,
                self.canvas.y() + (self.canvas.height() - self.panel.height()) // 2,
            )

    def show_toast(self, message):
        self.toast.setText(message)
        self.toast.adjustSize()
        self.toast.move(
            (self.width() - self.toast.width()) // 2, 76
        )
        self.toast.show()
        self.toast.raise_()
        QTimer.singleShot(2200, self.toast.hide)

    def on_save(self):
        try:
            self.model.save(PROFILE_DIR / (self.name + ".json"))
            self.show_toast(self.texts("saved", self.name))
        except OSError as error:
            self.show_toast(self.texts("save_failed", str(error)[:120]))

    def on_export(self):
        self.on_save()
        binary = os.environ.get("PHANTOM_CLI") or "phantom-droidloom-cli"
        try:
            subprocess.run(
                [binary, "export", "--profile", self.name],
                check=True,
                capture_output=True,
                text=True,
            )
            self.show_toast(self.texts("exported", str(UPSTREAM_DIR)))
        except (OSError, subprocess.CalledProcessError) as error:
            detail = getattr(error, "stderr", None) or error
            self.show_toast(self.texts("export_failed", str(detail).strip()[:120]))

    def on_language(self):
        self.texts.toggle()
        self.rebuild_ui()

    def rebuild_ui(self):
        layout = self.layout()
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None and widget is not self.canvas:
                widget.deleteLater()
        layout.addWidget(self.build_toolbar())
        layout.addWidget(self.canvas, 1)
        self.refresh_panel()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refresh_panel()

    def keyPressEvent(self, event):
        self.canvas.keyPressEvent(event)


def parse_arguments(argv):
    name = "default"
    screenshot = None
    screen = (1920, 1080)
    index = 0
    while index < len(argv):
        argument = argv[index]
        if argument == "--profile" and index + 1 < len(argv):
            index += 1
            name = argv[index]
        elif argument == "--screenshot" and index + 1 < len(argv):
            index += 1
            screenshot = argv[index]
        elif argument == "--screen" and index + 1 < len(argv):
            index += 1
            parts = argv[index].split("x")
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                screen = (int(parts[0]), int(parts[1]))
        index += 1
    return name, screenshot, screen


def main():
    name, screenshot, screen = parse_arguments(sys.argv[1:])
    app = QApplication(sys.argv[:1])
    app.setApplicationName("phantom-droidloom editor")
    texts = Texts()
    editor = Editor(name, screenshot, screen, texts)
    editor.showFullScreen()
    editor.canvas.setFocus()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
