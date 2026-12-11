//! Tests for the simplified schema and its translation into upstream nodes.

use crate::profile::{MouseCameraActivationMode, Node};
use crate::schema::to_upstream;
use crate::schema::{JoystickDirections, Point, PointKind, SimpleProfile, SimpleScreen};

fn sample() -> SimpleProfile {
    SimpleProfile {
        name: "test".into(),
        version: 1,
        screen: SimpleScreen { width: 1920, height: 1080 },
        points: vec![
            Point {
                id: "move".into(),
                kind: PointKind::Joystick,
                x: 0.19,
                y: 0.77,
                r: 0.075,
                key: None,
                keys: Some(JoystickDirections {
                    up: Some("W".into()),
                    down: Some("S".into()),
                    left: Some("A".into()),
                    right: Some("D".into()),
                }),
                sens: None,
            },
            Point {
                id: "attack".into(),
                kind: PointKind::Tap,
                x: 0.86,
                y: 0.79,
                r: 0.025,
                key: Some("MouseLeft".into()),
                keys: None,
                sens: None,
            },
            Point {
                id: "aim".into(),
                kind: PointKind::Look,
                x: 0.83,
                y: 0.77,
                r: 0.16,
                key: None,
                keys: None,
                sens: Some(1.2),
            },
        ],
    }
}

#[test]
fn tap_becomes_upstream_tap() {
    let profile = to_upstream(&sample());
    assert_eq!(profile.name, "test");
    assert_eq!(profile.version, 1);
    assert_eq!(profile.screen.as_ref().unwrap().width, 1920);
    assert_eq!(profile.nodes.len(), 3);
    match &profile.nodes[1] {
        Node::Tap { id, pos, key, slot, .. } => {
            assert_eq!(id, "attack");
            assert_eq!(key, "MouseLeft");
            assert!((pos.x - 0.86).abs() < 1e-9);
            assert_eq!(slot, &1);
        }
        other => panic!("expected a tap node, got {:?}", other),
    }
}

#[test]
fn joystick_carries_all_four_directions() {
    let profile = to_upstream(&sample());
    match &profile.nodes[0] {
        Node::Joystick { keys, radius, .. } => {
            assert_eq!(keys.up, "W");
            assert_eq!(keys.down, "S");
            assert_eq!(keys.left, "A");
            assert_eq!(keys.right, "D");
            assert!((radius - 0.075).abs() < 1e-9);
        }
        other => panic!("expected a joystick node, got {:?}", other),
    }
}

#[test]
fn look_becomes_mouse_camera() {
    let profile = to_upstream(&sample());
    match &profile.nodes[2] {
        Node::MouseCamera {
            anchor,
            reach,
            sensitivity,
            activation_mode,
            activation_key,
            ..
        } => {
            assert!((anchor.x - 0.83).abs() < 1e-9);
            assert!((reach - 0.16).abs() < 1e-9);
            assert!((sensitivity - 1.2).abs() < 1e-9);
            // An aim area without a key must not ask for one: upstream
            // rejects Toggle and WhileHeld without an activation key.
            assert_eq!(*activation_mode, MouseCameraActivationMode::AlwaysOn);
            assert!(activation_key.is_none());
        }
        other => panic!("expected a mouse camera node, got {:?}", other),
    }
}

#[test]
fn every_translated_profile_passes_upstream_validation() {
    let profile = to_upstream(&sample());
    let json = serde_json::to_string(&profile).expect("serialize");
    let checked: crate::profile::Profile =
        serde_json::from_str(&json).expect("the upstream profile must round-trip");
    checked
        .validate()
        .expect("the translated profile must pass the upstream validation");
}

#[test]
fn incomplete_points_are_reported() {
    let point = Point {
        id: "joy".into(),
        kind: PointKind::Joystick,
        x: 0.1,
        y: 0.1,
        r: 0.1,
        key: None,
        keys: Some(JoystickDirections {
            up: Some("W".into()),
            down: None,
            left: None,
            right: None,
        }),
        sens: None,
    };
    assert!(point.is_incomplete());
}

#[test]
fn tap_without_key_is_incomplete() {
    let point = Point {
        id: "tap".into(),
        kind: PointKind::Tap,
        x: 0.1,
        y: 0.1,
        r: 0.025,
        key: None,
        keys: None,
        sens: None,
    };
    assert!(point.is_incomplete());
}
