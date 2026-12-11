//! Editor state: the simplified profile and the interaction model.
//!
//! The interaction follows the key2touch pattern that users already know:
//!
//! * a small tool bar on top, the game fills the rest of the screen
//! * one panel on the right that only appears when something is selected
//! * clicking the game places a control and immediately starts binding
//! * pressing a physical key binds it right away
//! * a key drives at most one control; binding it elsewhere unbinds it
//! * a half-bound joystick is rolled back when you leave

use phantom_droidloom_core::schema::PointKind;

/// What the user is doing right now.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Mode {
    /// Nothing selected.
    Idle,
    /// A control is selected and can be dragged.
    Selected(usize),
    /// Waiting for a key press to bind a control.
    Binding {
        index: usize,
        /// Which joystick direction is being bound.
        direction: Option<Direction>,
        /// True while binding the four directions in sequence.
        sequence: bool,
        /// True when the control was created in this session.
        fresh: bool,
    },
}

/// A joystick direction.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Direction {
    Up,
    Down,
    Left,
    Right,
}

impl Direction {
    pub const ORDER: [Direction; 4] = [
        Direction::Up,
        Direction::Down,
        Direction::Left,
        Direction::Right,
    ];

    pub fn arrow(self) -> &'static str {
        match self {
            Direction::Up => "↑",
            Direction::Down => "↓",
            Direction::Left => "←",
            Direction::Right => "→",
        }
    }
}

/// The tool the user picked from the tool bar.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Tool {
    Select,
    Tap,
    ToggleTap,
    Joystick,
    Look,
    Skill,
}

impl Tool {
    pub fn label(self) -> &'static str {
        match self {
            Tool::Select => "select",
            Tool::Tap => "button",
            Tool::ToggleTap => "toggle",
            Tool::Joystick => "stick",
            Tool::Look => "aim",
            Tool::Skill => "skill",
        }
    }

    pub fn kind(self) -> Option<PointKind> {
        match self {
            Tool::Select => None,
            Tool::Tap => Some(PointKind::Tap),
            Tool::ToggleTap => Some(PointKind::ToggleTap),
            Tool::Joystick => Some(PointKind::Joystick),
            Tool::Look => Some(PointKind::Look),
            Tool::Skill => Some(PointKind::Skill),
        }
    }
}
