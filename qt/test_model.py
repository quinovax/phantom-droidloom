#!/usr/bin/env python3
"""Tests for the overlay editor model.

The model is the part of the editor that must be right: placement, binding,
key stealing, rollback and conversion. It has no Qt inside, so it is tested
without a display.

Run with:  python3 qt/test_model.py
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from phantom_droidloom_editor import (  # noqa: E402
    DIRECTIONS,
    JOY_R,
    LOOK_R,
    Model,
    TAP_R,
)


def fresh():
    return Model(
        {
            "name": "test",
            "version": 1,
            "screen": {"width": 1920, "height": 1080},
            "points": [],
        }
    )


def test_place_gives_each_point_its_own_id():
    model = fresh()
    first = model.place("tap", 0.1, 0.2)
    second = model.place("tap", 0.3, 0.4)
    assert model.point(first)["id"] != model.point(second)["id"]
    assert model.point(first)["r"] == TAP_R


def test_place_joystick_seeds_four_directions():
    model = fresh()
    index = model.place("joystick", 0.2, 0.8)
    point = model.point(index)
    assert set(point["keys"]) == set(DIRECTIONS)
    assert all(value is None for value in point["keys"].values())
    assert point["r"] == JOY_R


def test_place_look_uses_its_own_radius():
    model = fresh()
    index = model.place("look", 0.5, 0.5)
    assert model.point(index)["r"] == LOOK_R


def test_bind_sets_the_key():
    model = fresh()
    index = model.place("tap", 0.5, 0.5)
    model.start_binding(index)
    assert model.bind("K")
    assert model.point(index)["key"] == "K"
    assert model.binding is None


def test_binding_a_key_steals_it_from_another_control():
    model = fresh()
    first = model.place("tap", 0.1, 0.1)
    second = model.place("tap", 0.9, 0.9)
    model.start_binding(first)
    model.bind("K")
    model.start_binding(second)
    model.bind("K")
    assert model.point(first)["key"] is None
    assert model.point(second)["key"] == "K"


def test_binding_a_key_steals_it_from_a_joystick_direction():
    model = fresh()
    joystick = model.place("joystick", 0.2, 0.8)
    button = model.place("tap", 0.9, 0.9)
    model.start_binding(joystick, "up")
    model.bind("W")
    assert model.point(joystick)["keys"]["up"] == "W"
    model.start_binding(button)
    model.bind("W")
    assert model.point(joystick)["keys"]["up"] is None
    assert model.point(button)["key"] == "W"


def test_sequence_binding_walks_all_four_directions():
    model = fresh()
    index = model.place("joystick", 0.2, 0.8)
    model.start_binding(index, DIRECTIONS[0], sequence=True)
    for expected in ("W", "A", "S", "D"):
        assert model.bind(expected)
    keys = model.point(index)["keys"]
    assert keys == {"up": "W", "left": "A", "down": "S", "right": "D"}
    assert model.binding is None


def test_cancelling_a_half_built_control_removes_it():
    model = fresh()
    index = model.place("joystick", 0.2, 0.8)
    model.start_binding(index, DIRECTIONS[0], sequence=True)
    model.bind("W")
    model.cancel_binding()
    assert model.profile["points"] == []


def test_cancelling_a_complete_control_keeps_it():
    model = fresh()
    index = model.place("tap", 0.5, 0.5)
    model.start_binding(index)
    model.bind("K")
    model.cancel_binding()
    assert len(model.profile["points"]) == 1


def test_convert_replaces_the_binding_shape():
    model = fresh()
    index = model.place("tap", 0.5, 0.5)
    model.start_binding(index)
    model.bind("K")
    model.convert(index, "joystick")
    point = model.point(index)
    assert point["type"] == "joystick"
    assert point["key"] is None
    assert set(point["keys"]) == set(DIRECTIONS)
    assert point["r"] == JOY_R


def test_hit_finds_the_control_under_the_pointer():
    model = fresh()
    index = model.place("tap", 0.5, 0.5)
    model.point(index)["r"] = 0.05
    assert model.hit(0.5, 0.5) == index
    assert model.hit(0.95, 0.95) is None


def test_remove_drops_the_point_and_resets_selection():
    model = fresh()
    index = model.place("tap", 0.5, 0.5)
    model.selected = index
    model.remove(index)
    assert model.profile["points"] == []
    assert model.selected is None


def test_save_round_trips_through_json():
    model = fresh()
    index = model.place("joystick", 0.2, 0.8)
    model.start_binding(index, DIRECTIONS[0], sequence=True)
    for key in ("W", "A", "S", "D"):
        model.bind(key)

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "profile.json"
        model.save(path)
        payload = json.loads(path.read_text())

    assert payload["points"][0]["type"] == "joystick"
    assert payload["points"][0]["keys"]["up"] == "W"


def main():
    failures = 0
    for name, function in sorted(globals().items()):
        if not name.startswith("test_") or not callable(function):
            continue
        try:
            function()
            print("ok   %s" % name)
        except AssertionError as error:
            failures += 1
            print("FAIL %s: %s" % (name, error))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
