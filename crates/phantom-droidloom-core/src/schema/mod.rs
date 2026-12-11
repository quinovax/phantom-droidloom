//! Simplified, editor-friendly profile schema.
//!
//! The upstream Phantom profile schema is complete but wide: nine node kinds,
//! layers, macros and wheels. That is a fine runtime contract and a poor
//! editing contract. This module defines the small subset an editor needs,
//! plus a translation into upstream nodes.

pub mod translate;

pub use translate::to_upstream;

#[cfg(test)]
mod tests;

use serde::{Deserialize, Serialize};

/// A simplified profile: the only thing the editor writes.
#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct SimpleProfile {
    pub name: String,
    pub version: u32,
    pub screen: SimpleScreen,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub points: Vec<Point>,
}

#[derive(Debug, Clone, Copy, Deserialize, Serialize)]
pub struct SimpleScreen {
    pub width: u32,
    pub height: u32,
}

/// The control kinds an editor can place.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PointKind {
    /// A single press-and-hold button.
    Tap,
    /// A press that toggles a latched touch.
    ToggleTap,
    /// A virtual stick driven by four direction keys.
    Joystick,
    /// A mouse-driven camera area.
    Look,
    /// Hold the key, drag with the mouse, release to fire (MOBA skill).
    Skill,
}

/// One placeable control.
#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct Point {
    pub id: String,
    #[serde(rename = "type")]
    pub kind: PointKind,
    /// Normalized x, 0..1, relative to the Android screen.
    pub x: f64,
    /// Normalized y, 0..1, relative to the Android screen.
    pub y: f64,
    /// Radius as a fraction of screen height.
    #[serde(default = "default_tap_radius")]
    pub r: f64,
    /// Binding key for tap-like controls.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub key: Option<String>,
    /// Direction keys for a joystick.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub keys: Option<JoystickDirections>,
    /// Sensitivity multiplier for look/skill controls.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub sens: Option<f64>,
}

#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct JoystickDirections {
    pub up: Option<String>,
    pub down: Option<String>,
    pub left: Option<String>,
    pub right: Option<String>,
}

fn default_tap_radius() -> f64 {
    0.025
}

impl Point {
    /// True when the control still misses something it needs to work.
    pub fn is_incomplete(&self) -> bool {
        match self.kind {
            PointKind::Joystick => match &self.keys {
                None => true,
                Some(k) => {
                    k.up.is_none()
                        || k.down.is_none()
                        || k.left.is_none()
                        || k.right.is_none()
                }
            },
            PointKind::Tap | PointKind::ToggleTap | PointKind::Skill => self.key.is_none(),
            PointKind::Look => false,
        }
    }
}
