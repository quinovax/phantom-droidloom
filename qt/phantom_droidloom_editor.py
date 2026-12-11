#!/usr/bin/env python3
"""phantom-droidloom — a key2touch-style key mapper for droidloom.

Phantom is the backend: it captures evdev input on the host and injects
touches into the droidloom cell. This program is the front end, and it
mirrors what key2touch does:

  * a main window with the profile picker, the run switches and the display
    choice
  * a tray icon so mapping keeps running with the window closed
  * a transparent overlay editor where you click the game to place a control
    and press a key to bind it

The interface is bilingual. Use the language button, or PHANTOM_LANG=zh|en.
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QFont,
    QIcon,
    QImage,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

APP_ID = "io.github.quinovax.phantom_droidloom"
CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
PROFILE_DIR = CONFIG_HOME / "phantom-droidloom" / "profiles"
UPSTREAM_DIR = CONFIG_HOME / "phantom" / "profiles"
SETTINGS_FILE = CONFIG_HOME / "phantom-droidloom" / "settings.json"

TAP_R = 0.025
JOY_R = 0.075
LOOK_R = 0.16
SKILL_R = 0.10
SKILL_BTN = 0.035

SIZE_RANGE = {
    "tap": (0.008, 0.12),
    "toggle_tap": (0.008, 0.12),
    "joystick": (0.04, 0.30),
    "look": (0.15, 0.45),
    "skill": (0.03, 0.35),
}

KINDS = ("tap", "toggle_tap", "joystick", "look", "skill")
KIND_TEXT = {
    "tap": "button",
    "toggle_tap": "toggle",
    "joystick": "stick",
    "look": "aim",
    "skill": "skill",
}
DIRECTIONS = ("up", "left", "down", "right")
ARROW = {"up": "\u2191", "down": "\u2193", "left": "\u2190", "right": "\u2192"}


def clamp(value, low, high):
    return max(low, min(high, value))


def default_radius(kind):
    return {
        "tap": TAP_R,
        "toggle_tap": TAP_R,
        "joystick": JOY_R,
        "look": LOOK_R,
        "skill": SKILL_R,
    }[kind]


TEXT = {
    "zh": {
        "app": "phantom-droidloom",
        "profile": "配置",
        "new_profile": "新建配置…",
        "dup_profile": "复制当前配置…",
        "rename_profile": "重命名…",
        "delete_profile": "删除当前配置…",
        "manage": "配置管理",
        "no_points": "还没有按键点",
        "no_points_hint": "打开编辑器，在游戏画面上点击要触摸的位置，再按下对应的键。",
        "start_edit": "开始编辑布局",
        "edit_layout": "编辑布局",
        "run": "运行",
        "enable": "启用映射",
        "enable_hint": "关闭后按键直接传给桌面",
        "hk_aim": "瞄准 / 菜单触摸",
        "hk_capture": "抓取模式",
        "hk_pause": "暂停",
        "hk_quit": "退出守护进程",
        "display": "应用于显示器",
        "advanced": "高级设置",
        "folders": "文件夹",
        "open_config": "打开配置目录",
        "open_cache": "打开缓存目录",
        "save": "保存",
        "export": "导出",
        "delete": "删除",
        "kind": "类型",
        "binding": "绑定",
        "size": "大小",
        "press_key": "按键绑定",
        "waiting": "请按键…",
        "not_bound": "未绑定",
        "bind_all": "依次绑定 ↑ ← ↓ →",
        "aim_no_key": "视角区域不需要按键",
        "select": "选择",
        "button": "按钮",
        "toggle": "开关",
        "stick": "摇杆",
        "aim": "视角",
        "skill": "技能",
        "saved": "已保存 %s",
        "exported": "已导出到 %s",
        "save_failed": "保存失败：%s",
        "export_failed": "导出失败：%s",
        "controls": "%d 个控件",
        "points_summary": "%d 个按键",
        "joys_summary": "%d 个摇杆",
        "lang": "EN",
        "quit": "退出",
        "show_window": "显示主窗口",
        "edit": "编辑布局",
        "reset_touch": "重置触摸",
        "daemon_off": "守护进程未运行",
        "daemon_on": "守护进程运行中",
        "capture": "抓取",
        "profile_name": "配置名称",
        "ok": "确定",
        "cancel": "取消",
        "name_taken": "名称无效或已存在",
    },
    "en": {
        "app": "phantom-droidloom",
        "profile": "Profile",
        "new_profile": "New profile\u2026",
        "dup_profile": "Duplicate current\u2026",
        "rename_profile": "Rename\u2026",
        "delete_profile": "Delete current\u2026",
        "manage": "Profile menu",
        "no_points": "No controls yet",
        "no_points_hint": "Open the editor, click where the game button is, then press the key.",
        "start_edit": "Start editing the layout",
        "edit_layout": "Edit layout",
        "run": "Run",
        "enable": "Enable mapping",
        "enable_hint": "Off: keys reach the desktop directly",
        "hk_aim": "Aim / menu touch",
        "hk_capture": "Capture mode",
        "hk_pause": "Pause",
        "hk_quit": "Stop the daemon",
        "display": "Applies to display",
        "advanced": "Advanced",
        "folders": "Folders",
        "open_config": "Open config folder",
        "open_cache": "Open cache folder",
        "save": "save",
        "export": "export",
        "delete": "delete",
        "kind": "Kind",
        "binding": "Binding",
        "size": "Size",
        "press_key": "press a key",
        "waiting": "press a key\u2026",
        "not_bound": "not bound",
        "bind_all": "bind \u2191 \u2190 \u2193 \u2192 in order",
        "aim_no_key": "aim areas need no key",
        "select": "select",
        "button": "button",
        "toggle": "toggle",
        "stick": "stick",
        "aim": "aim",
        "skill": "skill",
        "saved": "saved %s",
        "exported": "exported to %s",
        "save_failed": "cannot save: %s",
        "export_failed": "export failed: %s",
        "controls": "%d control%s",
        "points_summary": "%d bindings",
        "joys_summary": "%d sticks",
        "lang": "\u4e2d\u6587",
        "quit": "Quit",
        "show_window": "Show window",
        "edit": "Edit layout",
        "reset_touch": "Reset touch",
        "daemon_off": "daemon not running",
        "daemon_on": "daemon running",
        "capture": "capture",
        "profile_name": "Profile name",
        "ok": "OK",
        "cancel": "Cancel",
        "name_taken": "invalid or taken name",
    },
}


class Texts:
    def __init__(self):
        language = os.environ.get("PHANTOM_LANG", "").lower()
        self.language = language if language in TEXT else "zh"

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


class Profile:
    """One profile: the controls plus the per-profile settings."""

    def __init__(self, data):
        self.data = data
        self.selected = None
        self.binding = None
        self.binding_fresh = False
        self.session = {}
        self._next_id = 1

    @property
    def points(self):
        return self.data["points"]

    @property
    def name(self):
        return self.data["name"]

    def point(self, index):
        if index is None or index < 0 or index >= len(self.points):
            return None
        return self.points[index]

    @staticmethod
    def blank(name, screen):
        return {
            "name": name,
            "version": 1,
            "screen": {"width": screen[0], "height": screen[1]},
            "global_sensitivity": 1.0,
            "points": [],
        }

    @classmethod
    def load(cls, name, screen):
        path = PROFILE_DIR / (name + ".json")
        if path.is_file():
            try:
                data = json.loads(path.read_text())
            except (OSError, ValueError):
                data = cls.blank(name, screen)
        else:
            data = cls.blank(name, screen)
        data.setdefault("name", name)
        data.setdefault("version", 1)
        data.setdefault("points", [])
        data.setdefault("screen", {"width": screen[0], "height": screen[1]})
        data.setdefault("global_sensitivity", 1.0)
        return cls(data)

    def save(self, name=None):
        PROFILES = PROFILE_DIR
        PROFILES.mkdir(parents=True, exist_ok=True)
        target = PROFILES / ((name or self.name) + ".json")
        target.write_text(
            json.dumps(self.data, indent=2, ensure_ascii=False) + "\n"
        )
        return target

    # -- editing -------------------------------------------------------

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
        self.points.append(point)
        index = len(self.points) - 1
        self.session[index] = None
        return index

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
            self.points.pop(index)
            self.session = {
                (i - 1 if i > index else i): value
                for i, value in self.session.items()
            }
            self.selected = None
            self.binding = None
        else:
            self.points[index] = original

    def steal(self, key, keep):
        for index, point in enumerate(self.points):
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
        if index is None or index < 0 or index >= len(self.points):
            return
        self.points.pop(index)
        self.session = {
            (i - 1 if i > index else i): value
            for i, value in self.session.items()
        }
        self.selected = None
        self.binding = None

    def hit(self, x, y, width, height):
        best = None
        for index, point in enumerate(self.points):
            px = point["x"] * width
            py = point["y"] * height
            radius = self.grab_radius(point, height) + 4
            distance = math.hypot(x - px, y - py)
            if distance <= radius and (best is None or distance < best[1]):
                best = (index, distance)
        return None if best is None else best[0]

    @staticmethod
    def grab_radius(point, height):
        """A skill control is grabbed by its button, not by its drag range."""
        if point["type"] == "skill":
            return SKILL_BTN * height
        return max(point.get("r", TAP_R) * height, 10)

    def label(self, point):
        kind = point["type"]
        if kind == "joystick":
            keys = point.get("keys") or {}
            return " ".join((keys.get(direction) or "?") for direction in DIRECTIONS)
        if kind == "look":
            return "aim"
        return point.get("key") or "?"


def list_profiles():
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    return sorted(path.stem for path in PROFILE_DIR.glob("*.json"))


def valid_name(name):
    return bool(name) and "/" not in name and name.strip() == name and len(name) < 64


def load_settings():
    try:
        return json.loads(SETTINGS_FILE.read_text())
    except (OSError, ValueError):
        return {}


def save_settings(settings):
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(
        json.dumps(settings, indent=2, ensure_ascii=False) + "\n"
    )


class Daemon:
    """Thin wrapper over the phantom-droidloom daemon."""

    def __init__(self):
        self.binary = os.environ.get("PHANTOM_DAEMON") or "phantom-droidloom"

    def _run(self, *args):
        try:
            return subprocess.run(
                [self.binary, *args],
                capture_output=True,
                text=True,
                timeout=30,
            )
        except (OSError, subprocess.SubprocessError):
            return None

    def running(self):
        result = self._run("status")
        return result is not None and result.returncode == 0

    def status(self):
        result = self._run("status")
        if result is None or result.returncode != 0:
            return {}
        payload = {}
        for line in result.stdout.splitlines():
            if ":" in line:
                key, _, value = line.partition(":")
                payload[key.strip()] = value.strip()
        return payload

    def load(self, path):
        return self._run("load", str(path))

    def capture(self, on):
        return self._run("enter-capture" if on else "exit-capture")

    def pause(self, on):
        return self._run("pause" if on else "resume")

    def shutdown(self):
        return self._run("shutdown")


class Canvas(QWidget):
    """Paints the controls and turns mouse input into editing operations."""

    changed = Signal()

    def __init__(self, profile, texts, background=None, parent=None):
        super().__init__(parent)
        self.profile = profile
        self.texts = texts
        self.background = background
        self.tool = "select"
        self.press_pos = None
        self.press_origin = None
        self.moved = 0.0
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

        for index, point in enumerate(self.profile.points):
            cx = point["x"] * width
            cy = point["y"] * height
            radius = max(point.get("r", TAP_R) * height, 4.0)
            selected = index == self.profile.selected
            binding = (
                self.profile.binding is not None
                and self.profile.binding[0] == index
            )

            if binding:
                ring = QColor(61, 212, 133, 240)
            elif selected:
                ring = QColor(250, 191, 64, 240)
            else:
                ring = QColor(107, 168, 240, 200)

            painter.setBrush(QBrush(QColor(20, 22, 28, 72)))
            painter.setPen(QPen(ring, 2.0))
            painter.drawEllipse(QPointF(cx, cy), radius, radius)

            painter.setBrush(QBrush(ring))
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(QPointF(cx, cy), 2.5, 2.5)

            if binding:
                painter.setBrush(Qt.NoBrush)
                painter.setPen(QPen(QColor(61, 212, 133, 150), 2.0))
                painter.drawEllipse(QPointF(cx, cy), radius + 6.0, radius + 6.0)

            if point["type"] == "look":
                painter.setBrush(Qt.NoBrush)
                painter.setPen(QPen(QColor(107, 168, 240, 70), 1.0))
                painter.drawEllipse(
                    QPointF(cx, cy),
                    point.get("r", LOOK_R) * height,
                    point.get("r", LOOK_R) * height,
                )

            text = self.profile.label(point)
            font = QFont()
            font.setPixelSize(14)
            font.setBold(binding)
            painter.setFont(font)
            metrics = painter.fontMetrics()
            text_width = metrics.horizontalAdvance(text)
            painter.setPen(QPen(QColor(255, 255, 255, 245)))
            painter.drawText(
                QPointF(cx - text_width / 2.0, cy - radius - 8.0), text
            )

        painter.end()

    def _normalized(self, position):
        return (
            position.x() / max(self.width(), 1),
            position.y() / max(self.height(), 1),
        )

    def mousePressEvent(self, event):
        position = event.position()
        self.press_pos = position
        self.moved = 0.0

        if event.button() == Qt.RightButton:
            self.profile.cancel_binding()
            index = self.profile.hit(
                position.x(), position.y(), self.width(), self.height()
            )
            if index is not None:
                self.profile.remove(index)
            self.press_origin = None
            self.changed.emit()
            self.update()
            return

        if event.button() != Qt.LeftButton:
            return

        nx, ny = self._normalized(position)

        if self.tool != "select":
            index = self.profile.place(self.tool, nx, ny)
            point = self.profile.point(index)
            self.press_origin = (point["x"], point["y"])
            if self.tool == "joystick":
                self.profile.start_binding(index, DIRECTIONS[0], sequence=True)
            elif self.tool != "look":
                self.profile.start_binding(index, None, sequence=False)
            self.changed.emit()
            self.update()
            return

        self.profile.cancel_binding()
        index = self.profile.hit(
            position.x(), position.y(), self.width(), self.height()
        )
        if index is None:
            index = self.profile.place("tap", nx, ny)
            self.press_origin = None
            self.profile.start_binding(index, None, sequence=False)
        else:
            point = self.profile.point(index)
            self.press_origin = (point["x"], point["y"])
            self.profile.selected = index
        self.changed.emit()
        self.update()

    def mouseMoveEvent(self, event):
        if self.press_pos is None or not (event.buttons() & Qt.LeftButton):
            return
        delta = event.position() - self.press_pos
        self.moved = max(self.moved, math.hypot(delta.x(), delta.y()))
        if self.press_origin is None:
            return
        point = self.profile.point(self.profile.selected)
        if point is None:
            return
        point["x"] = round(
            clamp(
                self.press_origin[0] + delta.x() / max(self.width(), 1), 0.0, 1.0
            ),
            6,
        )
        point["y"] = round(
            clamp(
                self.press_origin[1] + delta.y() / max(self.height(), 1), 0.0, 1.0
            ),
            6,
        )
        self.changed.emit()
        self.update()

    def mouseReleaseEvent(self, _event):
        if self.press_origin is not None and self.moved < 4.0:
            index = self.profile.selected
            point = self.profile.point(index)
            if point is not None:
                if point["type"] == "joystick":
                    self.profile.start_binding(index, DIRECTIONS[0], sequence=True)
                elif point["type"] in ("tap", "toggle_tap", "skill"):
                    self.profile.start_binding(index, None, sequence=False)
        self.press_pos = None
        self.press_origin = None
        self.changed.emit()

    def wheelEvent(self, event):
        position = event.position()
        index = self.profile.hit(
            position.x(), position.y(), self.width(), self.height()
        )
        if index is None:
            index = self.profile.selected
        point = self.profile.point(index)
        if point is None:
            return
        low, high = SIZE_RANGE[point["type"]]
        factor = 0.92 if event.angleDelta().y() > 0 else 1.08
        point["r"] = round(clamp(point.get("r", TAP_R) * factor, low, high), 5)
        self.changed.emit()
        self.update()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.profile.cancel_binding()
            self.changed.emit()
            self.update()
            return
        if self.profile.binding is None:
            super().keyPressEvent(event)
            return
        name = binding_name(event)
        if name is None:
            super().keyPressEvent(event)
            return
        self.profile.bind(name)
        self.changed.emit()
        self.update()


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
    """The inspector shown next to the selected control."""

    def __init__(self, profile, texts, actions, parent=None):
        super().__init__(parent)
        self.profile = profile
        self.texts = texts
        self.actions = actions
        self.setObjectName("panel")
        self.setStyleSheet(PANEL_CSS)
        self.setFixedWidth(292)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(14, 14, 14, 14)
        self.box.setSpacing(9)
        self.hide()

    def rebuild(self, index):
        while self.box.count():
            item = self.box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        point = self.profile.point(index)
        if point is None:
            self.hide()
            return

        title = QLabel("<b>%s</b>" % point["id"])
        self.box.addWidget(title)

        kinds = QHBoxLayout()
        kinds.setSpacing(3)
        group = QButtonGroup(self)
        group.setExclusive(True)
        for kind in KINDS:
            button = QPushButton(self.texts.kind[kind])
            button.setCheckable(True)
            button.setChecked(point["type"] == kind)
            button.setStyleSheet("padding: 5px 4px; font-size: 11px;")
            button.clicked.connect(
                lambda _checked=False, kind=kind, index=index: self.actions[
                    "convert"
                ](index, kind)
            )
            group.addButton(button)
            kinds.addWidget(button)
        self.box.addLayout(kinds)

        self.box.addWidget(self._binding_widget(index, point))

        position = QLabel("x %.4f   y %.4f" % (point["x"], point["y"]))
        position.setStyleSheet("color: #9aa0aa; font-size: 11px;")
        self.box.addWidget(position)

        self.box.addWidget(QLabel(self.texts("size")))
        size = QSlider(Qt.Horizontal)
        size.setMinimum(5)
        size.setMaximum(450)
        size.setValue(int(point.get("r", TAP_R) * 1000))
        size.valueChanged.connect(
            lambda value, index=index: self.actions["size"](index, value / 1000.0)
        )
        self.box.addWidget(size)

        remove = QPushButton(self.texts("delete"))
        remove.setObjectName("danger")
        remove.clicked.connect(
            lambda _checked=False, index=index: self.actions["delete"](index)
        )
        self.box.addWidget(remove)
        self.show()

    def _binding_widget(self, index, point):
        holder = QWidget()
        box = QVBoxLayout(holder)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)

        if point["type"] == "joystick":
            keys = point.get("keys") or {}
            grid = QGridLayout()
            grid.setSpacing(4)
            layout = {"up": (1, 0), "left": (0, 1), "down": (1, 1), "right": (2, 1)}
            for direction in DIRECTIONS:
                binding = (
                    self.profile.binding is not None
                    and self.profile.binding[0] == index
                    and self.profile.binding[1] == direction
                )
                label = (
                    self.texts("waiting")
                    if binding
                    else "%s %s" % (ARROW[direction], keys.get(direction) or "?")
                )
                button = QPushButton(label)
                button.setMinimumWidth(78)
                if binding:
                    button.setObjectName("wait")
                button.clicked.connect(
                    lambda _checked=False, index=index, direction=direction: self.actions[
                        "bind"
                    ](index, direction, False)
                )
                grid.addWidget(button, layout[direction][1], layout[direction][0])
            box.addLayout(grid)

            sequence = QPushButton(self.texts("bind_all"))
            sequence.clicked.connect(
                lambda _checked=False, index=index: self.actions["bind"](
                    index, DIRECTIONS[0], True
                )
            )
            box.addWidget(sequence)
            return holder

        if point["type"] == "look":
            note = QLabel(self.texts("aim_no_key"))
            note.setStyleSheet("color: #9aa0aa; font-size: 11px;")
            box.addWidget(note)
            return holder

        binding = (
            self.profile.binding is not None and self.profile.binding[0] == index
        )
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


PANEL_CSS = """
#panel { background: rgba(27,27,32,238); border-radius: 12px; }
QLabel { color: #f2f2f5; }
QPushButton { background: rgba(255,255,255,22); color: #f2f2f5;
              border: 1px solid rgba(255,255,255,40);
              border-radius: 6px; padding: 6px 9px; }
QPushButton:hover { background: rgba(255,255,255,46); }
QPushButton:checked { background: #3d6fd4; border-color: #5b8ef0; }
QPushButton#wait { background: #2e7d32; border-color: #4caf50; }
QPushButton#danger { background: #7d2e2e; border-color: #c0392b; }
QSlider::groove:horizontal { height: 4px; background: rgba(255,255,255,40);
                             border-radius: 2px; }
QSlider::handle:horizontal { width: 12px; margin: -5px 0;
                             background: #5b8ef0; border-radius: 6px; }
"""


EDITOR_CSS = """
QWidget#editorRoot { background: transparent; }
QFrame#bar { background: rgba(27,27,32,240); border-radius: 0 0 12px 12px; }
QFrame#bar QLabel { color: #f2f2f5; }
QFrame#bar QPushButton { background: rgba(255,255,255,22); color: #f2f2f5;
                          border: 1px solid rgba(255,255,255,38);
                          border-radius: 6px; padding: 6px 11px; }
QFrame#bar QPushButton:hover { background: rgba(255,255,255,44); }
QFrame#bar QPushButton:checked { background: #3d6fd4; border-color: #5b8ef0; }
QLabel#toast { background: rgba(0,0,0,225); color: white;
               border-radius: 8px; padding: 8px 16px; }
"""


class EditorWindow(QWidget):
    """Transparent full screen overlay: tool bar, canvas, inspector."""

    closed = Signal()

    def __init__(self, profile, texts, screenshot=None, screen=(1920, 1080)):
        super().__init__()
        self.texts = texts
        self.profile = profile

        self.setObjectName("editorRoot")
        self.setWindowTitle("phantom-droidloom editor")
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setStyleSheet(EDITOR_CSS)

        background = None
        if screenshot and Path(screenshot).is_file():
            image = QImage(str(Path(screenshot).resolve()))
            if not image.isNull():
                background = image

        self.canvas = Canvas(profile, texts, background, self)
        self.canvas.changed.connect(self.refresh)

        self.panel = Panel(
            profile,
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
        self.toast.setObjectName("toast")
        self.toast.hide()

        self.refresh()
        self.resize(*screen)

    def build_toolbar(self):
        bar = QFrame()
        bar.setObjectName("bar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(6)

        title = QLabel("<b>%s</b>" % self.profile.name)
        layout.addWidget(title)
        layout.addSpacing(8)

        self.tool_buttons = {}
        group = QButtonGroup(self)
        group.setExclusive(True)
        for kind in ("select",) + KINDS:
            label = (
                self.texts("select") if kind == "select" else self.texts.kind[kind]
            )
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
        self.counter.setStyleSheet("color: #9aa0aa;")
        layout.addWidget(self.counter)

        language = QPushButton(self.texts("lang"))
        language.clicked.connect(self.on_language)
        layout.addWidget(language)

        close = QPushButton("\u2715")
        close.clicked.connect(self.close)
        layout.addWidget(close)
        return bar

    def on_tool(self, kind):
        self.canvas.tool = kind
        if kind == "select":
            self.profile.cancel_binding()
            self.refresh()
            self.canvas.update()

    def on_convert(self, index, kind):
        self.profile.convert(index, kind)
        self.refresh()
        self.canvas.update()

    def on_bind(self, index, direction, sequence):
        self.profile.start_binding(index, direction, sequence)
        self.refresh()
        self.canvas.update()
        self.canvas.setFocus()

    def on_size(self, index, radius):
        point = self.profile.point(index)
        if point is not None:
            point["r"] = round(radius, 5)
            self.canvas.update()

    def on_delete(self, index):
        self.profile.remove(index)
        self.refresh()
        self.canvas.update()

    def refresh(self):
        count = len(self.profile.points)
        self.counter.setText(self.texts.controls(count))
        index = self.profile.selected
        self.panel.rebuild(index)
        point = self.profile.point(index)
        if point is not None:
            x = (
                self.canvas.x() + 18
                if point["x"] > 0.55
                else self.canvas.x() + self.canvas.width() - self.panel.width() - 18
            )
            y = self.canvas.y() + (self.canvas.height() - self.panel.height()) // 2
            self.panel.move(max(x, 0), max(y, 0))

    def show_toast(self, message):
        self.toast.setText(message)
        self.toast.adjustSize()
        self.toast.move((self.width() - self.toast.width()) // 2, 78)
        self.toast.show()
        self.toast.raise_()
        QTimer.singleShot(2200, self.toast.hide)

    def on_save(self):
        try:
            path = self.profile.save()
            self.show_toast(self.texts("saved", path.name))
        except OSError as error:
            self.show_toast(self.texts("save_failed", str(error)[:120]))

    def on_export(self):
        self.on_save()
        binary = os.environ.get("PHANTOM_CLI") or "phantom-droidloom-cli"
        try:
            subprocess.run(
                [binary, "export", "--profile", self.profile.name],
                check=True,
                capture_output=True,
                text=True,
            )
            self.show_toast(self.texts("exported", str(UPSTREAM_DIR)))
        except (OSError, subprocess.CalledProcessError) as error:
            detail = getattr(error, "stderr", None) or error
            self.show_toast(
                self.texts("export_failed", str(detail).strip()[:120])
            )

    def on_language(self):
        self.texts.toggle()
        self.rebuild()

    def rebuild(self):
        layout = self.layout()
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None and widget is not self.canvas:
                widget.deleteLater()
        layout.addWidget(self.build_toolbar())
        layout.addWidget(self.canvas, 1)
        self.refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refresh()

    def keyPressEvent(self, event):
        self.canvas.keyPressEvent(event)

    def closeEvent(self, event):
        self.profile.cancel_binding()
        try:
            self.profile.save()
        except OSError:
            pass
        self.closed.emit()
        super().closeEvent(event)


MAIN_CSS = """
QMainWindow, QWidget#root { background: #1c1c20; }
QLabel { color: #f2f2f5; }
QGroupBox { color: #b9bec7; border: 1px solid #33333a;
            border-radius: 10px; margin-top: 14px; padding: 12px 10px 8px; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 4px; }
QPushButton { background: rgba(255,255,255,22); color: #f2f2f5;
              border: 1px solid rgba(255,255,255,38);
              border-radius: 8px; padding: 8px 14px; }
QPushButton:hover { background: rgba(255,255,255,44); }
QPushButton#hero { background: #3d6fd4; border-color: #5b8ef0;
                   font-size: 15px; padding: 12px 26px; }
QPushButton#hero:hover { background: #4a7ee0; }
QComboBox { background: #26262c; color: #f2f2f5; border: 1px solid #3a3a42;
            border-radius: 6px; padding: 5px 8px; }
QCheckBox { color: #f2f2f5; }
QLabel#dim { color: #9aa0aa; }
QLabel#ok { color: #4caf50; }
QLabel#bad { color: #e06c60; }
QLabel#title { font-size: 19px; font-weight: bold; }
"""


class MainWindow(QMainWindow):
    edit_requested = Signal()
    quit_requested = Signal()

    def __init__(self, texts, daemon):
        super().__init__()
        self.texts = texts
        self.daemon = daemon
        self.settings = load_settings()
        self.profile = None
        self.setWindowTitle("phantom-droidloom")
        self.setMinimumSize(520, 660)
        self.resize(540, 700)
        self.setStyleSheet(MAIN_CSS)

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(16, 14, 16, 16)
        outer.setSpacing(14)

        outer.addLayout(self.build_header())
        outer.addWidget(self.build_layout_group())
        outer.addWidget(self.build_run_group())
        outer.addWidget(self.build_output_group())
        outer.addStretch(1)
        outer.addWidget(self.build_footer())

        self.load_profile(self.settings.get("last_profile"))

    # -- chrome --------------------------------------------------------

    def build_header(self):
        row = QHBoxLayout()
        row.setSpacing(8)

        self.profile_combo = QComboBox()
        self.profile_combo.setMinimumWidth(240)
        self.profile_combo.currentIndexChanged.connect(self.on_profile_changed)
        row.addWidget(self.profile_combo, 1)

        menu_button = QPushButton("\u22ee")
        menu = QMenu(self)
        menu.addAction(self.texts("new_profile"), lambda: self.ask_name("new"))
        menu.addAction(self.texts("dup_profile"), lambda: self.ask_name("dup"))
        menu.addAction(self.texts("rename_profile"), lambda: self.ask_name("rename"))
        menu.addAction(self.texts("delete_profile"), self.delete_profile)
        menu_button.setMenu(menu)
        row.addWidget(menu_button)

        language = QPushButton(self.texts("lang"))
        language.clicked.connect(self.on_language)
        row.addWidget(language)
        return row

    def build_layout_group(self):
        box = QGroupBox(self.texts("edit_layout"))
        layout = QVBoxLayout(box)
        layout.setSpacing(10)

        self.layout_title = QLabel(self.texts("no_points"))
        self.layout_title.setObjectName("title")
        layout.addWidget(self.layout_title)

        self.layout_hint = QLabel(self.texts("no_points_hint"))
        self.layout_hint.setObjectName("dim")
        self.layout_hint.setWordWrap(True)
        layout.addWidget(self.layout_hint)

        self.edit_button = QPushButton(self.texts("start_edit"))
        self.edit_button.setObjectName("hero")
        self.edit_button.clicked.connect(self.edit_requested.emit)
        layout.addWidget(self.edit_button)
        return box

    def build_run_group(self):
        box = QGroupBox(self.texts("run"))
        layout = QVBoxLayout(box)
        layout.setSpacing(8)

        self.enable = QCheckBox(self.texts("enable"))
        self.enable.setChecked(self.settings.get("enabled", True))
        self.enable.toggled.connect(self.on_enable)
        layout.addWidget(self.enable)

        hint = QLabel(self.texts("enable_hint"))
        hint.setObjectName("dim")
        layout.addWidget(hint)

        self.daemon_label = QLabel("")
        layout.addWidget(self.daemon_label)

        self.capture_button = QPushButton(self.texts("capture"))
        self.capture_button.setCheckable(True)
        self.capture_button.toggled.connect(self.on_capture)
        layout.addWidget(self.capture_button)
        return box

    def build_output_group(self):
        box = QGroupBox(self.texts("display"))
        layout = QVBoxLayout(box)
        self.output_label = QLabel("")
        self.output_label.setObjectName("dim")
        layout.addWidget(self.output_label)
        return box

    def build_footer(self):
        row = QHBoxLayout()
        row.setSpacing(8)

        advanced = QPushButton(self.texts("advanced"))
        advanced.clicked.connect(self.show_advanced)
        row.addWidget(advanced)

        folders = QPushButton(self.texts("folders"))
        menu = QMenu(self)
        menu.addAction(self.texts("open_config"), lambda: self.open_dir(PROFILE_DIR))
        menu.addAction(
            self.texts("open_cache"), lambda: self.open_dir(UPSTREAM_DIR)
        )
        folders.setMenu(menu)
        row.addWidget(folders)

        row.addStretch(1)
        quit_button = QPushButton(self.texts("quit"))
        quit_button.clicked.connect(self.quit_requested.emit)
        row.addWidget(quit_button)

        holder = QWidget()
        holder.setLayout(row)
        return holder

    # -- state ---------------------------------------------------------

    def reload_profiles(self, select=None):
        names = list_profiles() or ["default"]
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        self.profile_combo.addItems(names)
        self.profile_combo.blockSignals(False)
        target = select or self.settings.get("last_profile") or names[0]
        if target not in names:
            target = names[0]
        self.profile_combo.setCurrentText(target)
        return target

    def load_profile(self, name=None):
        name = self.reload_profiles(name)
        screen = (1920, 1080)
        status = self.daemon.status()
        raw = status.get("screen", "")
        if "x" in raw:
            try:
                width, height = raw.split("x")
                screen = (int(width), int(height))
            except ValueError:
                pass
        self.profile = Profile.load(name, screen)
        self.settings["last_profile"] = name
        save_settings(self.settings)
        self.refresh()

    def refresh(self):
        if self.profile is None:
            return
        count = len(self.profile.points)
        if count == 0:
            self.layout_title.setText(self.texts("no_points"))
            self.layout_hint.setText(self.texts("no_points_hint"))
            self.edit_button.setText(self.texts("start_edit"))
        else:
            joys = sum(1 for p in self.profile.points if p["type"] == "joystick")
            parts = [self.texts("points_summary", count - joys)]
            if joys:
                parts.append(self.texts("joys_summary", joys))
            self.layout_title.setText(self.profile.name)
            self.layout_hint.setText("\uff0c".join(parts) if self.texts.language == "zh" else ", ".join(parts))
            self.edit_button.setText(self.texts("edit_layout"))

        screen = self.profile.data.get("screen") or {}
        self.output_label.setText(
            "%sx%s" % (screen.get("width", "?"), screen.get("height", "?"))
        )

        running = self.daemon.running()
        self.daemon_label.setText(
            self.texts("daemon_on") if running else self.texts("daemon_off")
        )
        self.daemon_label.setObjectName("ok" if running else "bad")
        self.daemon_label.style().unpolish(self.daemon_label)
        self.daemon_label.style().polish(self.daemon_label)

    # -- actions -------------------------------------------------------

    def on_profile_changed(self, _index):
        name = self.profile_combo.currentText()
        if self.profile is not None and name == self.profile.name:
            return
        if self.profile is not None:
            try:
                self.profile.save()
            except OSError:
                pass
        self.load_profile(name)
        self.push_to_daemon()

    def on_enable(self, checked):
        self.settings["enabled"] = checked
        save_settings(self.settings)
        self.daemon.pause(not checked)
        self.refresh()

    def on_capture(self, checked):
        self.daemon.capture(checked)

    def on_language(self):
        self.texts.toggle()
        self.retranslate()

    def retranslate(self):
        saved = self.profile
        self.centralWidget().deleteLater()

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(16, 14, 16, 16)
        outer.setSpacing(14)
        outer.addLayout(self.build_header())
        outer.addWidget(self.build_layout_group())
        outer.addWidget(self.build_run_group())
        outer.addWidget(self.build_output_group())
        outer.addStretch(1)
        outer.addWidget(self.build_footer())
        self.profile = saved
        if self.profile is not None:
            self.reload_profiles(self.profile.name)
        self.refresh()

    def ask_name(self, mode):
        from PySide6.QtWidgets import QInputDialog

        default = {
            "new": "",
            "dup": (self.profile.name + " copy") if self.profile else "",
            "rename": self.profile.name if self.profile else "",
        }[mode]
        name, ok = QInputDialog.getText(
            self, self.texts("profile_name"), self.texts("profile_name"), text=default
        )
        if not ok:
            return
        name = name.strip()
        if not valid_name(name):
            QMessageBox.warning(self, "", self.texts("name_taken"))
            return
        if mode != "rename" and (PROFILE_DIR / (name + ".json")).exists():
            QMessageBox.warning(self, "", self.texts("name_taken"))
            return
        if mode == "new":
            Profile.blank(name, (1920, 1080))
            data = Profile.blank(name, (1920, 1080))
            (PROFILE_DIR).mkdir(parents=True, exist_ok=True)
            (PROFILE_DIR / (name + ".json")).write_text(
                json.dumps(data, indent=2, ensure_ascii=False) + "\n"
            )
        elif mode == "dup" and self.profile is not None:
            data = json.loads(json.dumps(self.profile.data))
            data["name"] = name
            (PROFILE_DIR / (name + ".json")).write_text(
                json.dumps(data, indent=2, ensure_ascii=False) + "\n"
            )
        else:
            old = PROFILE_DIR / (self.profile.name + ".json")
            if old.exists():
                old.unlink()
            self.profile.data["name"] = name
            self.profile.save()
        self.load_profile(name)

    def delete_profile(self):
        if self.profile is None:
            return
        path = PROFILE_DIR / (self.profile.name + ".json")
        if path.exists():
            path.unlink()
        self.profile = None
        self.load_profile()

    def push_to_daemon(self):
        if self.profile is None:
            return
        try:
            path = self.profile.save()
        except OSError:
            return
        try:
            subprocess.run(
                [
                    os.environ.get("PHANTOM_CLI") or "phantom-droidloom-cli",
                    "export",
                    "--profile",
                    self.profile.name,
                ],
                check=True,
                capture_output=True,
                timeout=30,
            )
        except (OSError, subprocess.SubprocessError):
            return
        self.daemon.load(UPSTREAM_DIR / (self.profile.name + ".json"))

    def show_advanced(self):
        QMessageBox.information(
            self,
            self.texts("advanced"),
            "\n".join(
                [
                    "config: %s" % PROFILE_DIR,
                    "upstream: %s" % UPSTREAM_DIR,
                    "settings: %s" % SETTINGS_FILE,
                ]
            ),
        )

    @staticmethod
    def open_dir(path):
        subprocess.Popen(["xdg-open", str(path)])

    def closeEvent(self, event):
        if self.profile is not None:
            try:
                self.profile.save()
            except OSError:
                pass
        super().closeEvent(event)


def make_icon():
    """A small generated icon so the tray does not need an asset."""
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setBrush(QBrush(QColor(61, 111, 212)))
    painter.setPen(Qt.NoPen)
    painter.drawRoundedRect(4, 4, 56, 56, 14, 14)
    painter.setPen(QPen(QColor(255, 255, 255), 5))
    painter.drawEllipse(QPointF(32, 32), 13, 13)
    painter.end()
    return QIcon(pixmap)


class App(QObject):
    def __init__(self, argv):
        super().__init__()
        self.app = QApplication(argv)
        self.app.setApplicationName("phantom-droidloom")
        self.app.setQuitOnLastWindowClosed(False)
        self.texts = Texts()
        self.daemon = Daemon()
        self.editor = None

        self.window = MainWindow(self.texts, self.daemon)
        self.window.edit_requested.connect(self.open_editor)
        self.window.quit_requested.connect(self.quit)
        self.window.installEventFilter(self)

        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(make_icon())
            self.tray.setToolTip("phantom-droidloom")
            menu = QMenu()
            menu.addAction(self.texts("show_window"), self.show_window)
            self.enable_action = QAction(self.texts("enable"), menu)
            self.enable_action.setCheckable(True)
            self.enable_action.setChecked(self.window.enable.isChecked())
            self.enable_action.triggered.connect(self.window.enable.setChecked)
            menu.addAction(self.enable_action)
            menu.addAction(self.texts("edit"), self.open_editor)
            menu.addSeparator()
            menu.addAction(self.texts("quit"), self.quit)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(self.on_tray)
            self.tray.show()

        self.window.show()

    def eventFilter(self, obj, event):
        from PySide6.QtCore import QEvent

        if obj is self.window and event.type() == QEvent.Close:
            if self.tray is not None:
                self.window.hide()
                return True
        return super().eventFilter(obj, event)

    def on_tray(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            self.toggle_window()

    def show_window(self):
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def toggle_window(self):
        if self.window.isVisible():
            self.window.hide()
        else:
            self.show_window()

    def open_editor(self):
        if self.editor is not None:
            self.editor.show()
            self.editor.raise_()
            self.editor.canvas.setFocus()
            return
        profile = self.window.profile
        if profile is None:
            return
        screen = profile.data.get("screen") or {"width": 1920, "height": 1080}
        self.editor = EditorWindow(
            profile,
            self.texts,
            screenshot=os.environ.get("PHANTOM_SCREENSHOT"),
            screen=(screen.get("width", 1920), screen.get("height", 1080)),
        )
        self.editor.closed.connect(self.on_editor_closed)
        self.editor.showFullScreen()
        self.editor.canvas.setFocus()

    def on_editor_closed(self):
        self.editor = None
        self.window.refresh()

    def quit(self):
        if self.tray is not None:
            self.tray.hide()
        self.app.quit()

    def run(self):
        return self.app.exec()


def parse_arguments(argv):
    """--profile NAME, --editor, --screenshot PATH, --screen WxH."""
    options = {"profile": None, "editor": False, "screenshot": None, "screen": None}
    index = 0
    while index < len(argv):
        argument = argv[index]
        if argument == "--editor":
            options["editor"] = True
        elif argument == "--profile" and index + 1 < len(argv):
            index += 1
            options["profile"] = argv[index]
        elif argument == "--screenshot" and index + 1 < len(argv):
            index += 1
            options["screenshot"] = argv[index]
            os.environ["PHANTOM_SCREENSHOT"] = argv[index]
        elif argument == "--screen" and index + 1 < len(argv):
            index += 1
            options["screen"] = argv[index]
        index += 1
    return options


def main():
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    options = parse_arguments(sys.argv[1:])
    app = App(sys.argv[:1])
    if options["profile"]:
        app.window.load_profile(options["profile"])
    if options["editor"]:
        app.open_editor()
    return app.run()


if __name__ == "__main__":
    sys.exit(main())
