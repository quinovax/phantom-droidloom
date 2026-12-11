#!/usr/bin/env python3
"""phantom-droidloom overlay editor.

A GTK4 overlay that sits on top of the running game. The interaction model is
the one key2touch users already know:

  * a thin tool bar on top, the game fills the rest of the screen
  * one panel on the right, visible only when a control is selected
  * clicking the game places a control and immediately starts binding
  * pressing a physical key binds it right away
  * a key drives at most one control; binding it elsewhere unbinds it there
  * a half-built control is rolled back when you leave it

Phantom (via phantom-droidloom) is the backend: this editor only writes the
simplified profile, and the daemon does the injection.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

APP_ID = "io.github.quinovax.phantom_droidloom"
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

STYLE = b"""
.phantom-bar { background: alpha(#1b1b20, 0.92); border-radius: 0 0 12px 12px; padding: 10px; }
.phantom-panel { background: alpha(#1b1b20, 0.96); border-radius: 12px; padding: 14px; }
.phantom-toast { background: alpha(#000, 0.85); color: #fff; border-radius: 8px; padding: 8px 14px; }
button.phantom-wait { background: #2e7d32; color: #fff; }
"""

KINDS = ("tap", "toggle_tap", "joystick", "look", "skill")
KIND_LABEL = {
    "tap": "button",
    "toggle_tap": "toggle",
    "joystick": "stick",
    "look": "aim",
    "skill": "skill",
}
DIRECTIONS = ("up", "down", "left", "right")
ARROW = {"up": "\u2191", "down": "\u2193", "left": "\u2190", "right": "\u2192"}


def default_radius(kind):
    return {
        "tap": TAP_R,
        "toggle_tap": TAP_R,
        "joystick": JOY_R,
        "look": LOOK_R,
        "skill": SKILL_R,
    }[kind]


class Model:
    """The profile and the editing operations, with no GTK inside."""

    def __init__(self, profile):
        self.profile = profile
        self.selected = None
        self.binding = None  # (index, direction or None, sequence)
        self.binding_fresh = False
        self.session = {}  # index -> original dict (None when newly created)
        self._next_id = 1

    # -- persistence ---------------------------------------------------

    @staticmethod
    def load(path, name, screen):
        if path.is_file():
            try:
                data = json.loads(path.read_text())
                data.setdefault("name", name)
                data.setdefault("version", 1)
                data.setdefault("points", [])
                data.setdefault("screen", {"width": screen[0], "height": screen[1]})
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
        path.write_text(json.dumps(self.profile, indent=2, ensure_ascii=False) + "\n")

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
        self.profile["points"].append(point)
        index = len(self.profile["points"]) - 1
        self.session[index] = None
        return index

    def point(self, index):
        if index is None or index >= len(self.profile["points"]):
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
            # shift the recorded session indices
            self.session = {
                (i - 1 if i > index else i): value
                for i, value in self.session.items()
            }
            self.selected = None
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
        if index is None or index >= len(self.profile["points"]):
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
            return " ".join((keys.get(direction) or "?") for direction in DIRECTIONS)
        if kind == "look":
            return "aim"
        return point.get("key") or "?"


class Editor(Gtk.Application):
    def __init__(self, name, screenshot):
        super().__init__(application_id=APP_ID)
        self.name = name
        self.screenshot = screenshot
        self.model = None
        self.window = None
        self.area = None
        self.panel = None
        self.toolbar = None
        self.toast = None
        self.tool = None  # None = select mode
        self.drag_origin = None
        self.screen = (1920, 1080)

    # -- lifecycle -----------------------------------------------------

    def do_activate(self):
        if self.window is not None:
            self.window.present()
            return
        self._load_style()
        self.model = Model.load(
            PROFILE_DIR / (self.name + ".json"), self.name, self.screen
        )
        self.window = Gtk.ApplicationWindow(application=self)
        self.window.set_title("phantom-droidloom editor")
        self.window.set_decorated(False)
        self.window.set_default_size(*self.screen)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.toolbar = self._build_toolbar()
        root.append(self.toolbar)

        overlay = Gtk.Overlay()
        overlay.set_child(self._build_background())
        self.area = Gtk.DrawingArea()
        self.area.set_draw_func(self._draw)
        self.area.set_hexpand(True)
        self.area.set_vexpand(True)
        overlay.add_overlay(self.area)
        self.panel = self._build_panel()
        overlay.add_overlay(self.panel)

        self.toast = Gtk.Label(visible=False)
        self.toast.add_css_class("phantom-toast")
        self.toast.set_halign(Gtk.Align.CENTER)
        self.toast.set_valign(Gtk.Align.START)
        self.toast.set_margin_top(70)
        overlay.add_overlay(self.toast)

        root.append(overlay)
        self.window.set_child(root)
        self._wire_input()
        self._refresh(select=None)
        self.window.present()
        self.window.fullscreen()

    def _load_style(self):
        provider = Gtk.CssProvider()
        provider.load_from_data(STYLE)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    def _build_background(self):
        picture = Gtk.Picture()
        picture.set_content_fit(Gtk.ContentFit.FILL)
        if self.screenshot and Path(self.screenshot).is_file():
            picture.set_filename(str(Path(self.screenshot).resolve()))
        else:
            picture.set_paintable(None)
        return picture

    # -- tool bar ------------------------------------------------------

    def _build_toolbar(self):
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        bar.add_css_class("phantom-bar")

        title = Gtk.Label(label=self.name)
        title.set_markup("<b>%s</b>" % self.name)
        bar.append(title)
        bar.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))

        self.counter = None
        self.tool_buttons = {}
        group = None
        for kind in ("select",) + KINDS:
            label = "select" if kind == "select" else KIND_LABEL[kind]
            button = Gtk.ToggleButton(label=label)
            if group is None:
                group = button
            else:
                button.set_group(group)
            button.connect("toggled", self._on_tool, kind)
            bar.append(button)
            self.tool_buttons[kind] = button
        self.counter = Gtk.Label(label="0 controls")
        self.counter.add_css_class("dim-label")
        bar.append(self.counter)
        self.tool_buttons["select"].set_active(True)

        bar.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))

        save = Gtk.Button(label="save")
        save.connect("clicked", lambda _b: self._save())
        bar.append(save)

        export = Gtk.Button(label="export")
        export.connect("clicked", lambda _b: self._export())
        bar.append(export)

        self.counter = Gtk.Label(label="0 controls")
        return bar

    def _on_tool(self, button, kind):
        if not button.get_active():
            return
        self.tool = None if kind == "select" else kind
        if self.tool is None:
            self.model.cancel_binding()
            self._refresh(self.model.selected)

    # -- panel ---------------------------------------------------------

    def _build_panel(self):
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        panel.add_css_class("phantom-panel")
        panel.set_halign(Gtk.Align.END)
        panel.set_valign(Gtk.Align.CENTER)
        panel.set_margin_end(18)
        panel.set_size_request(280, -1)
        panel.set_visible(False)
        return panel

    def _clear_panel(self):
        child = self.panel.get_first_child()
        while child is not None:
            following = child.get_next_sibling()
            self.panel.remove(child)
            child = following

    # -- input ---------------------------------------------------------

    def _wire_input(self):
        click = Gtk.GestureClick()
        click.set_button(1)
        click.connect("pressed", self._on_press)
        self.area.add_controller(click)

        drag = Gtk.GestureDrag()
        drag.set_button(1)
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-update", self._on_drag_update)
        drag.connect("drag-end", self._on_drag_end)
        self.area.add_controller(drag)

        scroll = Gtk.EventControllerScroll()
        scroll.set_flags(Gtk.EventControllerScrollFlags.VERTICAL)
        scroll.connect("scroll", self._on_scroll)
        self.area.add_controller(scroll)

        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_key)
        self.window.add_controller(keys)

    def _normalized(self, x, y):
        width = max(self.area.get_width(), 1)
        height = max(self.area.get_height(), 1)
        return x / width, y / height

    def _on_press(self, _gesture, _count, x, y):
        nx, ny = self._normalized(x, y)
        if self.tool is not None:
            index = self.model.place(self.tool, nx, ny)
            if self.tool == "joystick":
                self.model.start_binding(index, DIRECTIONS[0], sequence=True)
            elif self.tool != "look":
                self.model.start_binding(index, None, sequence=False)
            self._refresh(index)
            self.area.queue_draw()
            return
        index = self.model.hit(nx, ny)
        self.model.selected = index
        self._refresh(index)
        self.area.queue_draw()

    def _on_drag_begin(self, _gesture, _x, _y):
        self.drag_origin = None
        index = self.model.selected
        if index is None or self.tool is not None:
            return
        point = self.model.point(index)
        if point is not None:
            self.drag_origin = (index, point["x"], point["y"])

    def _on_drag_update(self, _gesture, ox, oy):
        if self.drag_origin is None:
            return
        index, x0, y0 = self.drag_origin
        width = max(self.area.get_width(), 1)
        height = max(self.area.get_height(), 1)
        point = self.model.point(index)
        if point is None:
            return
        point["x"] = round(min(max(x0 + ox / width, 0.0), 1.0), 6)
        point["y"] = round(min(max(y0 + oy / height, 0.0), 1.0), 6)
        self.area.queue_draw()
        self._refresh(index)

    def _on_drag_end(self, _gesture, _ox, _oy):
        self.drag_origin = None

    def _on_scroll(self, _controller, _dx, dy):
        index = self.model.selected
        point = self.model.point(index)
        if point is None:
            return False
        step = 0.005 if dy < 0 else -0.005
        point["r"] = round(min(max(point.get("r", TAP_R) + step, 0.005), 0.4), 5)
        self.area.queue_draw()
        self._refresh(index)
        return True

    def _on_key(self, _controller, keyval, _keycode, state):
        key_name = Gdk.keyval_name(Gdk.keyval_to_upper(keyval)) or ""
        if keyval == Gdk.KEY_Escape:
            self.model.cancel_binding()
            self._refresh(self.model.selected)
            self.area.queue_draw()
            return True
        if self.model.binding is None:
            return False
        name = self._binding_name(keyval, key_name, state)
        if name is None:
            return False
        self.model.bind(name)
        self._refresh(self.model.selected)
        self.area.queue_draw()
        return True

    @staticmethod
    def _binding_name(keyval, key_name, state):
        named = {
            Gdk.KEY_space: "Space",
            Gdk.KEY_Return: "Enter",
            Gdk.KEY_Tab: "Tab",
            Gdk.KEY_BackSpace: "Backspace",
            Gdk.KEY_Delete: "Delete",
            Gdk.KEY_Up: "Up",
            Gdk.KEY_Down: "Down",
            Gdk.KEY_Left: "Left",
            Gdk.KEY_Right: "Right",
        }
        for number in range(1, 11):
            named[getattr(Gdk, "KEY_F%d" % number)] = "F%d" % number
        if keyval in named:
            base = named[keyval]
        elif len(key_name) == 1 and key_name.isalnum():
            base = key_name
        else:
            return None
        modifiers = []
        if state & Gdk.ModifierType.CONTROL_MASK:
            modifiers.append("LeftCtrl")
        if state & Gdk.ModifierType.ALT_MASK:
            modifiers.append("LeftAlt")
        if state & Gdk.ModifierType.SHIFT_MASK and len(base) > 1:
            modifiers.append("LeftShift")
        return "+".join(modifiers + [base])

    # -- drawing -------------------------------------------------------

    def _draw(self, _area, cr, width, height):
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()

        for index, point in enumerate(self.model.profile["points"]):
            cx = point["x"] * width
            cy = point["y"] * height
            radius = max(point.get("r", TAP_R) * height, 4)
            selected = index == self.model.selected
            binding = self.model.binding is not None and self.model.binding[0] == index

            if binding:
                cr.set_source_rgba(0.24, 0.83, 0.52, 0.95)
            elif selected:
                cr.set_source_rgba(0.98, 0.75, 0.25, 0.95)
            else:
                cr.set_source_rgba(0.42, 0.66, 0.94, 0.85)

            cr.set_line_width(2.0)
            cr.arc(cx, cy, radius, 0, 6.283185307179586)
            cr.stroke()

            cr.set_source_rgba(0.1, 0.1, 0.12, 0.55)
            cr.arc(cx, cy, radius, 0, 6.283185307179586)
            cr.fill()

            cr.set_source_rgba(1, 1, 1, 0.95)
            cr.select_font_face(
                "Sans", 0, 1 if binding else 0
            )
            cr.set_font_size(13)
            text = self.model.label(point)
            extents = cr.text_extents(text)
            cr.move_to(cx - extents.width / 2, cy - radius - 8)
            cr.show_text(text)

            if binding:
                cr.set_source_rgba(0.24, 0.83, 0.52, 0.9)
                cr.arc(cx, cy, radius + 5, 0, 6.283185307179586)
                cr.stroke()

    # -- panel ---------------------------------------------------------

    def _refresh(self, select):
        if self.panel is None or self.counter is None:
            return
        count = len(self.model.profile["points"])
        self.counter.set_label(
            "%d control%s" % (count, "" if count == 1 else "s")
        )
        self._clear_panel()
        point = self.model.point(select)
        if point is None:
            self.panel.set_visible(False)
            return

        self.panel.set_visible(True)
        self.panel.set_halign(
            Gtk.Align.START if point["x"] > 0.55 else Gtk.Align.END
        )

        heading = Gtk.Label(label=point["id"])
        heading.set_markup("<b>%s</b>" % point["id"])
        heading.set_xalign(0)
        self.panel.append(heading)

        kinds = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        kinds.set_homogeneous(True)
        group = None
        for kind in KINDS:
            button = Gtk.ToggleButton(label=KIND_LABEL[kind])
            button.set_active(point["type"] == kind)
            if group is None:
                group = button
            else:
                button.set_group(group)
            button.connect("toggled", self._on_convert, select, kind)
            kinds.append(button)
        self.panel.append(kinds)

        self.panel.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
        self.panel.append(self._binding_widget(select, point))

        position = Gtk.Label(
            label="x %.4f   y %.4f" % (point["x"], point["y"])
        )
        position.set_xalign(0)
        self.panel.append(position)

        size = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.005, 0.4, 0.005)
        size.set_value(point.get("r", TAP_R))
        size.connect("value-changed", self._on_size, select)
        self.panel.append(size)

        delete = Gtk.Button(label="delete")
        delete.add_css_class("destructive-action")
        delete.connect("clicked", self._on_delete, select)
        self.panel.append(delete)

    def _binding_widget(self, index, point):
        if point["type"] == "joystick":
            grid = Gtk.Grid(row_spacing=4, column_spacing=4)
            grid.set_halign(Gtk.Align.CENTER)
            keys = point.get("keys") or {}
            layout = {"up": (1, 0), "left": (0, 1), "down": (1, 1), "right": (2, 1)}
            for direction in DIRECTIONS:
                binding = (
                    self.model.binding is not None
                    and self.model.binding[0] == index
                    and self.model.binding[1] == direction
                )
                label = (
                    "\u2026"
                    if binding
                    else "%s %s" % (ARROW[direction], keys.get(direction) or "?")
                )
                button = Gtk.Button(label=label)
                button.set_size_request(76, -1)
                if binding:
                    button.add_css_class("phantom-wait")
                button.connect("clicked", self._on_bind, index, direction, False)
                grid.attach(button, layout[direction][0], layout[direction][1], 1, 1)
            wrapper = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            wrapper.append(grid)
            sequence = Gtk.Button(label="bind \u2191 \u2190 \u2193 \u2192 in order")
            sequence.add_css_class("flat")
            sequence.connect("clicked", self._on_bind, index, DIRECTIONS[0], True)
            wrapper.append(sequence)
            return wrapper

        if point["type"] == "look":
            note = Gtk.Label(label="aim areas need no key")
            note.set_xalign(0)
            note.add_css_class("dim-label")
            return note

        binding = self.model.binding is not None and self.model.binding[0] == index
        current = "\u2026" if binding else (point.get("key") or "not bound")
        button = Gtk.Button(label="press a key  (%s)" % current)
        if binding:
            button.add_css_class("phantom-wait")
        button.connect("clicked", self._on_bind, index, None, False)
        return button

    def _on_convert(self, button, index, kind):
        if not button.get_active():
            return
        self.model.convert(index, kind)
        self._refresh(index)
        self.area.queue_draw()

    def _on_bind(self, _button, index, direction, sequence):
        self.model.start_binding(index, direction, sequence)
        self._refresh(index)
        self.area.queue_draw()

    def _on_size(self, scale, index):
        point = self.model.point(index)
        if point is not None:
            point["r"] = round(scale.get_value(), 5)
            self.area.queue_draw()

    def _on_delete(self, _button, index):
        self.model.remove(index)
        self._refresh(None)
        self.area.queue_draw()

    # -- actions -------------------------------------------------------

    def _toast(self, text):
        self.toast.set_label(text)
        self.toast.set_visible(True)
        GLib.timeout_add(
            2200,
            lambda: (self.toast.set_visible(False), False)[1],
        )

    def _save(self):
        try:
            self.model.save(PROFILE_DIR / (self.name + ".json"))
            self._toast("saved %s.json" % self.name)
        except OSError as error:
            self._toast("cannot save: %s" % error)

    def _export(self):
        self._save()
        binary = os.environ.get("PHANTOM_CLI") or "phantom-droidloom-cli"
        try:
            subprocess.run(
                [binary, "export", "--profile", self.name],
                check=True,
                capture_output=True,
                text=True,
            )
            self._toast("exported to %s" % (UPSTREAM_DIR / (self.name + ".json")))
        except (OSError, subprocess.CalledProcessError) as error:
            detail = getattr(error, "stderr", None) or error
            self._toast("export failed: %s" % str(detail).strip()[:120])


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
    app = Editor(name, screenshot)
    app.screen = screen
    return app.run([sys.argv[0]])


if __name__ == "__main__":
    sys.exit(main())
