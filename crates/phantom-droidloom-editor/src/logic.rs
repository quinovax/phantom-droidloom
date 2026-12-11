//! The editing operations: place, bind, steal, convert, roll back.

use phantom_droidloom_core::schema::{JoystickDirections, Point, PointKind, SimpleProfile};

use crate::state::{Direction, Mode, Tool};

/// Everything the editor needs to manipulate one profile.
pub struct Editor {
    pub profile: SimpleProfile,
    pub mode: Mode,
    pub tool: Tool,
    /// Points created in this session, with their original value (None when new).
    pub session_points: Vec<(usize, Option<Point>)>,
    /// The id counter for new points.
    next_id: u32,
}

impl Editor {
    pub fn new(profile: SimpleProfile) -> Self {
        Self {
            profile,
            mode: Mode::Idle,
            tool: Tool::Select,
            session_points: Vec::new(),
            next_id: 1,
        }
    }

    /// Place a new control at normalized coordinates.
    pub fn place(&mut self, kind: PointKind, x: f64, y: f64) -> usize {
        let id = format!("point{}", self.next_id);
        self.next_id += 1;
        let point = Point {
            id,
            kind,
            x,
            y,
            r: default_radius(kind),
            key: None,
            keys: if kind == PointKind::Joystick {
                Some(JoystickDirections {
                    up: None,
                    down: None,
                    left: None,
                    right: None,
                })
            } else {
                None
            },
            sens: None,
        };
        self.profile.points.push(point);
        let index = self.profile.points.len() - 1;
        self.session_points.push((index, None));
        index
    }

    /// Start binding a control.
    pub fn start_binding(&mut self, index: usize, direction: Option<Direction>, sequence: bool) {
        self.mode = Mode::Binding {
            index,
            direction,
            sequence,
            fresh: self.session_points.iter().any(|(i, orig)| *i == index && orig.is_none()),
        };
    }

    /// Bind a physical key to the control that is waiting for one.
    pub fn bind(&mut self, key: &str) -> bool {
        let Mode::Binding {
            index,
            direction,
            sequence,
            ..
        } = self.mode
        else {
            return false;
        };

        // A key drives at most one control.
        self.steal(key, index);

        match direction {
            Some(dir) => {
                if let Some(keys) = self.profile.points[index].keys.as_mut() {
                    match dir {
                        Direction::Up => keys.up = Some(key.to_string()),
                        Direction::Down => keys.down = Some(key.to_string()),
                        Direction::Left => keys.left = Some(key.to_string()),
                        Direction::Right => keys.right = Some(key.to_string()),
                    }
                }
                let next = Direction::ORDER
                    .iter()
                    .position(|d| *d == dir)
                    .map(|i| i + 1)
                    .unwrap_or(0);
                if sequence && next < Direction::ORDER.len() {
                    self.mode = Mode::Binding {
                        index,
                        direction: Some(Direction::ORDER[next]),
                        sequence,
                        fresh: self.session_points
                            .iter()
                            .any(|(i, orig)| *i == index && orig.is_none()),
                    };
                } else {
                    self.mode = Mode::Idle;
                }
            }
            None => {
                self.profile.points[index].key = Some(key.to_string());
                self.mode = Mode::Idle;
            }
        }
        true
    }

    /// Unbind a key from every other control.
    fn steal(&mut self, key: &str, keep: usize) {
        for (index, point) in self.profile.points.iter_mut().enumerate() {
            if index == keep {
                continue;
            }
            if point.key.as_deref() == Some(key) {
                point.key = None;
            }
            if let Some(keys) = point.keys.as_mut() {
                for slot in [
                    &mut keys.up,
                    &mut keys.down,
                    &mut keys.left,
                    &mut keys.right,
                ] {
                    if slot.as_deref() == Some(key) {
                        *slot = None;
                    }
                }
            }
        }
    }

    /// Cancel a pending binding and roll back a half-built control.
    pub fn cancel_binding(&mut self) {
        if let Mode::Binding { index, fresh, .. } = self.mode {
            if fresh && self.profile.points[index].is_incomplete() {
                self.rollback(index);
            }
        }
        self.mode = Mode::Idle;
    }

    /// Remove a control that was created in this session, or restore it.
    fn rollback(&mut self, index: usize) {
        let original = self
            .session_points
            .iter()
            .find(|(i, _)| *i == index)
            .and_then(|(_, orig)| orig.clone());
        match original {
            None => {
                self.profile.points.remove(index);
                self.session_points.retain(|(i, _)| *i != index);
            }
            Some(original) => {
                self.profile.points[index] = original;
            }
        }
        self.mode = Mode::Idle;
    }

    /// Change the kind of a control in place.
    pub fn convert(&mut self, index: usize, kind: PointKind) {
        let Some(point) = self.profile.points.get_mut(index) else {
            return;
        };
        if point.kind == kind {
            return;
        }
        point.kind = kind;
        point.r = default_radius(kind);
        point.key = None;
        point.sens = None;
        point.keys = if kind == PointKind::Joystick {
            Some(JoystickDirections {
                up: None,
                down: None,
                left: None,
                right: None,
            })
        } else {
            None
        };
    }

    /// Delete a control.
    pub fn remove(&mut self, index: usize) {
        if index >= self.profile.points.len() {
            return;
        }
        self.profile.points.remove(index);
        self.session_points.retain(|(i, _)| *i != index);
        self.mode = Mode::Idle;
    }

    /// Find the control under a normalized position.
    pub fn hit(&self, x: f64, y: f64) -> Option<usize> {
        let mut best: Option<(usize, f64)> = None;
        for (index, point) in self.profile.points.iter().enumerate() {
            let dx = point.x - x;
            let dy = point.y - y;
            let distance = (dx * dx + dy * dy).sqrt();
            if distance <= point.r && best.map(|(_, d)| distance < d).unwrap_or(true) {
                best = Some((index, distance));
            }
        }
        best.map(|(index, _)| index)
    }
}

/// Default radius for a control kind, as a fraction of screen height.
pub fn default_radius(kind: PointKind) -> f64 {
    match kind {
        PointKind::Tap | PointKind::ToggleTap => 0.025,
        PointKind::Joystick => 0.075,
        PointKind::Look => 0.16,
        PointKind::Skill => 0.10,
    }
}
