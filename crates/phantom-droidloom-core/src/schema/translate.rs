//! Translate the simplified schema into upstream Phantom nodes.
//!
//! The editor writes `SimpleProfile`; the running daemon wants upstream
//! `Profile`. Keeping the translation here means the daemon, `phantom audit`
//! and every existing tool keep working unchanged.

use crate::profile::JoystickKeys;
use crate::profile::MouseCameraActivationMode;
use crate::profile::Node;
use crate::profile::Profile;
use crate::profile::RelPos;
use crate::profile::ScreenOverride;

use super::{JoystickDirections, PointKind, SimpleProfile};

/// Build an upstream profile from the simplified one.
pub fn to_upstream(profile: &SimpleProfile) -> Profile {
    let mut nodes: Vec<Node> = Vec::new();
    let mut slot: u8 = 0;

    for point in &profile.points {
        let node = match point.kind {
            PointKind::Tap => match &point.key {
                Some(key) => Some(Node::Tap {
                    id: point.id.clone(),
                    layer: String::new(),
                    slot: next_slot(&mut slot),
                    pos: rel(point.x, point.y),
                    key: key.clone(),
                }),
                None => None,
            },
            PointKind::ToggleTap => match &point.key {
                Some(key) => Some(Node::ToggleTap {
                    id: point.id.clone(),
                    layer: String::new(),
                    slot: next_slot(&mut slot),
                    pos: rel(point.x, point.y),
                    key: key.clone(),
                }),
                None => None,
            },
            PointKind::Joystick => {
                let directions = point.keys.clone().unwrap_or(JoystickDirections {
                    up: None,
                    down: None,
                    left: None,
                    right: None,
                });
                Some(Node::Joystick {
                    id: point.id.clone(),
                    layer: String::new(),
                    slot: next_slot(&mut slot),
                    pos: rel(point.x, point.y),
                    radius: point.r,
                    keys: JoystickKeys {
                        up: directions.up.unwrap_or_default(),
                        down: directions.down.unwrap_or_default(),
                        left: directions.left.unwrap_or_default(),
                        right: directions.right.unwrap_or_default(),
                    },
                })
            }
            PointKind::Look => Some(Node::MouseCamera {
                id: point.id.clone(),
                layer: String::new(),
                slot: next_slot(&mut slot),
                anchor: rel(point.x, point.y),
                reach: point.r,
                sensitivity: point.sens.unwrap_or(1.0),
                curve: Default::default(),
                // AlwaysOn needs no key; Toggle and WhileHeld do. An aim area
                // that follows the mouse without a key is what the editor
                // promises, so AlwaysOn is the right default here.
                activation_mode: MouseCameraActivationMode::AlwaysOn,
                activation_key: None,
                invert_y: false,
                legacy_region: None,
            }),
            PointKind::Skill => Some(Node::MouseCamera {
                id: point.id.clone(),
                layer: String::new(),
                slot: next_slot(&mut slot),
                anchor: rel(point.x, point.y),
                reach: point.r,
                sensitivity: point.sens.unwrap_or(1.0),
                curve: Default::default(),
                activation_mode: MouseCameraActivationMode::WhileHeld,
                activation_key: point.key.clone(),
                invert_y: false,
                legacy_region: None,
            }),
        };
        if let Some(node) = node {
            nodes.push(node);
        }
    }

    Profile {
        name: profile.name.clone(),
        version: 1,
        screen: Some(ScreenOverride {
            width: profile.screen.width,
            height: profile.screen.height,
        }),
        global_sensitivity: 1.0,
        nodes,
    }
}

fn next_slot(slot: &mut u8) -> u8 {
    let current = *slot;
    *slot = slot.saturating_add(1);
    current
}

fn rel(x: f64, y: f64) -> RelPos {
    RelPos { x, y }
}
