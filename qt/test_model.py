#!/usr/bin/env python3
"""Tests for the mapper model.

Placement, binding, key stealing, rollback and conversion are the parts that
must be right, and none of them need a display.

Run with:  python3 qt/test_model.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import phantom_droidloom_editor as editor  # noqa: E402
from phantom_droidloom_editor import (  # noqa: E402
    DIRECTIONS,
    JOY_R,
    LOOK_R,
    Profile,
    TAP_R,
)


def fresh():
    return Profile(Profile.blank("test", (1920, 1080)))


def test_blank_profile_has_the_expected_shape():
    profile = fresh()
    assert profile.data["version"] == 1
    assert profile.points == []
    assert profile.data["screen"] == {"width": 1920, "height": 1080}


def test_place_gives_each_point_its_own_id():
    profile = fresh()
    first = profile.place("tap", 0.1, 0.2)
    second = profile.place("tap", 0.3, 0.4)
    assert profile.point(first)["id"] != profile.point(second)["id"]
    assert profile.point(first)["r"] == TAP_R


def test_place_joystick_seeds_four_directions():
    profile = fresh()
    index = profile.place("joystick", 0.2, 0.8)
    point = profile.point(index)
    assert set(point["keys"]) == set(DIRECTIONS)
    assert all(value is None for value in point["keys"].values())
    assert point["r"] == JOY_R


def test_place_look_uses_its_own_radius():
    profile = fresh()
    index = profile.place("look", 0.5, 0.5)
    assert profile.point(index)["r"] == LOOK_R


def test_bind_sets_the_key():
    profile = fresh()
    index = profile.place("tap", 0.5, 0.5)
    profile.start_binding(index)
    assert profile.bind("K")
    assert profile.point(index)["key"] == "K"
    assert profile.binding is None


def test_binding_a_key_steals_it_from_another_control():
    profile = fresh()
    first = profile.place("tap", 0.1, 0.1)
    second = profile.place("tap", 0.9, 0.9)
    profile.start_binding(first)
    profile.bind("K")
    profile.start_binding(second)
    profile.bind("K")
    assert profile.point(first)["key"] is None
    assert profile.point(second)["key"] == "K"


def test_binding_a_key_steals_it_from_a_joystick_direction():
    profile = fresh()
    joystick = profile.place("joystick", 0.2, 0.8)
    button = profile.place("tap", 0.9, 0.9)
    profile.start_binding(joystick, "up")
    profile.bind("W")
    assert profile.point(joystick)["keys"]["up"] == "W"
    profile.start_binding(button)
    profile.bind("W")
    assert profile.point(joystick)["keys"]["up"] is None
    assert profile.point(button)["key"] == "W"


def test_sequence_binding_follows_wasd():
    profile = fresh()
    index = profile.place("joystick", 0.2, 0.8)
    profile.start_binding(index, DIRECTIONS[0], sequence=True)
    for expected in ("W", "A", "S", "D"):
        assert profile.bind(expected)
    keys = profile.point(index)["keys"]
    assert keys == {"up": "W", "left": "A", "down": "S", "right": "D"}
    assert profile.binding is None


def test_cancelling_a_half_built_control_removes_it():
    profile = fresh()
    index = profile.place("joystick", 0.2, 0.8)
    profile.start_binding(index, DIRECTIONS[0], sequence=True)
    profile.bind("W")
    profile.cancel_binding()
    assert profile.points == []


def test_cancelling_a_complete_control_keeps_it():
    profile = fresh()
    index = profile.place("tap", 0.5, 0.5)
    profile.start_binding(index)
    profile.bind("K")
    profile.cancel_binding()
    assert len(profile.points) == 1


def test_convert_replaces_the_binding_shape():
    profile = fresh()
    index = profile.place("tap", 0.5, 0.5)
    profile.start_binding(index)
    profile.bind("K")
    profile.convert(index, "joystick")
    point = profile.point(index)
    assert point["type"] == "joystick"
    assert point["key"] is None
    assert set(point["keys"]) == set(DIRECTIONS)
    assert point["r"] == JOY_R


def test_hit_finds_the_control_under_the_pointer():
    profile = fresh()
    index = profile.place("tap", 0.5, 0.5)
    profile.point(index)["r"] = 0.05
    assert profile.hit(0.5 * 1920, 0.5 * 1080, 1920, 1080) == index
    assert profile.hit(0.95 * 1920, 0.95 * 1080, 1920, 1080) is None


def test_skill_is_grabbed_by_its_button_not_its_range():
    profile = fresh()
    index = profile.place("skill", 0.5, 0.5)
    profile.point(index)["r"] = 0.30
    height = 1080
    button = editor.SKILL_BTN * height
    assert profile.hit(0.5 * 1920, 0.5 * 1080 + button - 2, 1920, height) == index
    assert profile.hit(0.5 * 1920, 0.5 * 1080 + button + 20, 1920, height) is None


def test_remove_drops_the_point_and_resets_selection():
    profile = fresh()
    index = profile.place("tap", 0.5, 0.5)
    profile.selected = index
    profile.remove(index)
    assert profile.points == []
    assert profile.selected is None


def test_save_round_trips_through_json():
    profile = fresh()
    index = profile.place("joystick", 0.2, 0.8)
    profile.start_binding(index, DIRECTIONS[0], sequence=True)
    for key in ("W", "A", "S", "D"):
        profile.bind(key)

    with tempfile.TemporaryDirectory() as directory:
        original = editor.PROFILE_DIR
        editor.PROFILE_DIR = Path(directory)
        try:
            path = profile.save()
            assert path.is_file()
            payload = editor.json.loads(path.read_text())
        finally:
            editor.PROFILE_DIR = original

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
