//! phantom-droidloom overlay editor.
//!
//! A full screen transparent overlay that sits on top of the running game:
//! the game stays visible, the tool bar is a thin strip on top, and a single
//! panel on the right appears only when a control is selected.

use std::path::PathBuf;

use eframe::egui;
use phantom_droidloom_core::schema::{PointKind, SimpleProfile, SimpleScreen};

mod logic;
mod state;

use logic::Editor;
use state::{Direction, Mode, Tool};

const SIMPLE_DIR: &str = "phantom-droidloom/profiles";

fn main() -> eframe::Result<()> {
    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_inner_size([1280.0, 800.0])
            .with_decorations(false)
            .with_transparent(true)
            .with_always_on_top(),
        ..Default::default()
    };

    eframe::run_native(
        "phantom-droidloom editor",
        options,
        Box::new(|_cc| Ok(Box::new(EditorApp::new()))),
    )
}

struct EditorApp {
    editor: Editor,
    profile_name: String,
    profile_path: PathBuf,
    toast: Option<String>,
    dirty: bool,
}

impl EditorApp {
    fn new() -> Self {
        let (name, path, screen) = read_arguments();
        let profile = load_or_create(&name, screen);
        Self {
            editor: Editor::new(profile),
            profile_name: name,
            profile_path: path,
            toast: None,
            dirty: false,
        }
    }

    fn notify(&mut self, message: &str) {
        self.toast = Some(message.to_string());
    }

    fn save(&mut self) {
        let json = match serde_json::to_string_pretty(&self.editor.profile) {
            Ok(text) => text,
            Err(error) => {
                self.notify(&format!("cannot serialize profile: {}", error));
                return;
            }
        };
        if let Some(parent) = self.profile_path.parent() {
            if let Err(error) = std::fs::create_dir_all(parent) {
                self.notify(&format!("cannot create {}: {}", parent.display(), error));
                return;
            }
        }
        match std::fs::write(&self.profile_path, format!("{}\n", json)) {
            Ok(()) => {
                self.dirty = false;
                self.notify("saved");
            }
            Err(error) => self.notify(&format!("cannot save: {}", error)),
        }
    }
}

impl eframe::App for EditorApp {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        egui::TopBottomPanel::top("toolbar").show(ctx, |ui| {
            self.draw_toolbar(ui);
        });

        egui::SidePanel::right("inspector")
            .exact_width(280.0)
            .show(ctx, |ui| {
                self.draw_inspector(ui);
            });

        egui::CentralPanel::default().show(ctx, |ui| {
            self.draw_canvas(ui);
        });

        capture_binding_keys(ctx, &mut self.editor);

        // Escape leaves a pending binding; a half-built control is rolled back.
        if ctx.input(|input| input.key_pressed(egui::Key::Escape)) {
            self.editor.cancel_binding();
        }

        if let Some(message) = self.toast.clone() {
            egui::Area::new(egui::Id::new("toast"))
                .anchor(egui::Align2::LEFT_BOTTOM, egui::vec2(16.0, -16.0))
                .show(ctx, |ui| {
                    ui.label(egui::RichText::new(message).strong());
                });
            self.toast = None;
        }
    }
}

impl EditorApp {
    fn draw_toolbar(&mut self, ui: &mut egui::Ui) {
        ui.horizontal(|ui| {
            ui.label(egui::RichText::new(&self.profile_name).strong());
            ui.separator();

            for tool in [
                Tool::Select,
                Tool::Tap,
                Tool::ToggleTap,
                Tool::Joystick,
                Tool::Look,
                Tool::Skill,
            ] {
                let selected = self.editor.tool == tool;
                if ui
                    .selectable_label(selected, tool.label())
                    .on_hover_text(tool_hint(tool))
                    .clicked()
                {
                    self.editor.tool = tool;
                    if tool == Tool::Select {
                        self.editor.mode = Mode::Idle;
                    }
                }
            }

            ui.separator();
            if ui.button("save").clicked() {
                self.save();
            }
            if ui.button("export").clicked() {
                self.save();
                self.notify("saved; run: phantom-droidloom export");
            }

            ui.separator();
            let count = self.editor.profile.points.len();
            ui.label(format!("{} controls", count));
        });
    }

    fn draw_inspector(&mut self, ui: &mut egui::Ui) {
        let selected = match self.editor.mode {
            Mode::Selected(index) | Mode::Binding { index, .. } => Some(index),
            Mode::Idle => None,
        };

        let Some(index) = selected else {
            self.draw_point_list(ui);
            return;
        };

        // Copy the values we display so the borrow of the profile ends before
        // the closures that mutate it start.
        let Some(snapshot) = self.editor.profile.points.get(index).cloned() else {
            return;
        };

        ui.label(egui::RichText::new(&snapshot.id).heading());
        ui.separator();

        ui.label("Kind");
        ui.horizontal_wrapped(|ui| {
            for (kind, label) in [
                (PointKind::Tap, "button"),
                (PointKind::ToggleTap, "toggle"),
                (PointKind::Joystick, "stick"),
                (PointKind::Look, "aim"),
                (PointKind::Skill, "skill"),
            ] {
                let active = snapshot.kind == kind;
                if ui.selectable_label(active, label).clicked() {
                    self.editor.convert(index, kind);
                }
            }
        });

        ui.add_space(6.0);
        ui.label("Binding");

        if snapshot.kind == PointKind::Joystick {
            ui.horizontal(|ui| {
                for direction in Direction::ORDER {
                    let key = snapshot
                        .keys
                        .as_ref()
                        .and_then(|k| match direction {
                            Direction::Up => k.up.clone(),
                            Direction::Down => k.down.clone(),
                            Direction::Left => k.left.clone(),
                            Direction::Right => k.right.clone(),
                        })
                        .unwrap_or_else(|| "?".to_string());
                    let text = format!("{} {}", direction.arrow(), key);
                    if ui.button(text).clicked() {
                        self.editor.start_binding(index, Some(direction), false);
                    }
                }
            });
            if ui.button("bind all four in order").clicked() {
                self.editor.start_binding(index, Some(Direction::ORDER[0]), true);
            }
        } else if snapshot.kind == PointKind::Look {
            ui.label("aim areas need no key");
        } else {
            let key = snapshot.key.clone().unwrap_or_else(|| "not bound".to_string());
            if ui.button(format!("press a key ({})", key)).clicked() {
                self.editor.start_binding(index, None, false);
            }
        }

        ui.add_space(6.0);
        ui.label(format!("position: {:.4}, {:.4}", snapshot.x, snapshot.y));
        let mut radius = snapshot.r;
        if ui
            .add(egui::Slider::new(&mut radius, 0.005..=0.4).text("size"))
            .changed()
        {
            if let Some(point) = self.editor.profile.points.get_mut(index) {
                point.r = radius;
            }
        }

        ui.add_space(6.0);
        if ui.button("delete").clicked() {
            self.editor.remove(index);
        }
    }

    /// The list shown when nothing is selected.
    fn draw_point_list(&mut self, ui: &mut egui::Ui) {
        ui.label("Select a control, or pick a tool and click the game.");
        ui.separator();
        ui.label("Controls");
        egui::ScrollArea::vertical().show(ui, |ui| {
            let mut picked = None;
            for i in 0..self.editor.profile.points.len() {
                let point = &self.editor.profile.points[i];
                let label = format!("{} ({:?})", point.id, point.kind);
                if ui.selectable_label(false, label).clicked() {
                    picked = Some(i);
                }
            }
            if let Some(index) = picked {
                self.editor.mode = Mode::Selected(index);
            }
        });
    }

    fn draw_canvas(&mut self, ui: &mut egui::Ui) {
        let (rect, response) = ui.allocate_exact_size(
            ui.available_size(),
            egui::Sense::click_and_drag(),
        );

        let painter = ui.painter();
        painter.rect_filled(rect, 0.0, egui::Color32::from_black_alpha(40));

        let to_point = |pos: egui::Pos2| {
            (
                ((pos.x - rect.left()) / rect.width()) as f64,
                ((pos.y - rect.top()) / rect.height()) as f64,
            )
        };

        for (index, point) in self.editor.profile.points.iter().enumerate() {
            let center = egui::pos2(
                rect.left() + point.x as f32 * rect.width(),
                rect.top() + point.y as f32 * rect.height(),
            );
            let radius = (point.r * rect.height() as f64) as f32;
            let selected = matches!(
                self.editor.mode,
                Mode::Selected(i) | Mode::Binding { index: i, .. } if i == index
            );
            let color = if selected {
                egui::Color32::from_rgb(120, 220, 160)
            } else {
                egui::Color32::from_rgb(120, 170, 230)
            };
            painter.circle_stroke(center, radius, egui::Stroke::new(2.0_f32, color));

            let label = point.key.clone().unwrap_or_else(|| match &point.keys {
                Some(keys) => format!(
                    "{} {}{}{}",
                    keys.up.clone().unwrap_or_default(),
                    keys.down.clone().unwrap_or_default(),
                    keys.left.clone().unwrap_or_default(),
                    keys.right.clone().unwrap_or_default()
                ),
                None => String::new(),
            });
            painter.text(
                center + egui::vec2(0.0, -radius - 6.0),
                egui::Align2::CENTER_BOTTOM,
                label,
                egui::FontId::proportional(13.0),
                egui::Color32::WHITE,
            );
        }

        // Clicking places a control or selects the one under the pointer.
        if response.clicked() {
            let pointer = match response.interact_pointer_pos {
                Some(pointer) => pointer,
                None => return,
            };
            let (x, y) = to_point(pointer);
            if let Some(kind) = self.editor.tool.kind() {
                let index = self.editor.place(kind, x, y);
                if kind == PointKind::Joystick {
                    self.editor
                        .start_binding(index, Some(Direction::ORDER[0]), true);
                } else if kind != PointKind::Look {
                    self.editor.start_binding(index, None, false);
                } else {
                    self.editor.mode = Mode::Selected(index);
                }
            } else if let Some(index) = self.editor.hit(x, y) {
                self.editor.mode = Mode::Selected(index);
            } else {
                self.editor.mode = Mode::Idle;
            }
        }

        // Dragging moves the selected control.
        if response.dragged() {
            if let Mode::Selected(index) = self.editor.mode {
                let delta = response.drag_delta();
                let scale_x = rect.width() as f64;
                let scale_y = rect.height() as f64;
                if let Some(point) = self.editor.profile.points.get_mut(index) {
                    point.x = (point.x + delta.x as f64 / scale_x).clamp(0.0, 1.0);
                    point.y = (point.y + delta.y as f64 / scale_y).clamp(0.0, 1.0);
                }
            }
        }
    }
}

fn tool_hint(tool: Tool) -> &'static str {
    match tool {
        Tool::Select => "select and drag existing controls",
        Tool::Tap => "click the game to drop a button, then press a key",
        Tool::ToggleTap => "click the game to drop a latching button",
        Tool::Joystick => "click the game to drop a stick, then bind the four keys",
        Tool::Look => "click the game to drop a mouse-driven aim area",
        Tool::Skill => "click the game to drop a hold-and-aim skill button",
    }
}

/// Capture a key press while the editor waits for a binding.
fn capture_binding_keys(ctx: &egui::Context, editor: &mut Editor) {
    if !matches!(editor.mode, Mode::Binding { .. }) {
        return;
    }

    let mut bound: Option<String> = None;
    ctx.input(|input| {
        let shift = input.modifiers.shift;
        let ctrl = input.modifiers.ctrl;
        let alt = input.modifiers.alt;
        for event in &input.events {
            if let egui::Event::Key {
                key,
                pressed: true,
                repeat: false,
                ..
            } = event
            {
                if let Some(name) = egui_key_to_binding(*key, shift, ctrl, alt) {
                    bound = Some(name);
                    break;
                }
            }
        }
    });
    if let Some(key) = bound {
        editor.bind(&key);
    }
}

/// Map an egui key to a Phantom binding name.
fn egui_key_to_binding(key: egui::Key, shift: bool, ctrl: bool, alt: bool) -> Option<String> {
    let plain = match key {
        egui::Key::ArrowUp => "Up",
        egui::Key::ArrowDown => "Down",
        egui::Key::ArrowLeft => "Left",
        egui::Key::ArrowRight => "Right",
        egui::Key::Space => "Space",
        egui::Key::Enter => "Enter",
        egui::Key::Escape => "Escape",
        egui::Key::Tab => "Tab",
        egui::Key::Backspace => "Backspace",
        egui::Key::Delete => "Delete",
        egui::Key::F1 => "F1",
        egui::Key::F2 => "F2",
        egui::Key::F3 => "F3",
        egui::Key::F4 => "F4",
        egui::Key::F5 => "F5",
        egui::Key::F6 => "F6",
        egui::Key::F7 => "F7",
        egui::Key::F8 => "F8",
        egui::Key::F9 => "F9",
        egui::Key::F10 => "F10",
        egui::Key::A => "A",
        egui::Key::B => "B",
        egui::Key::C => "C",
        egui::Key::D => "D",
        egui::Key::E => "E",
        egui::Key::F => "F",
        egui::Key::G => "G",
        egui::Key::H => "H",
        egui::Key::I => "I",
        egui::Key::J => "J",
        egui::Key::K => "K",
        egui::Key::L => "L",
        egui::Key::M => "M",
        egui::Key::N => "N",
        egui::Key::O => "O",
        egui::Key::P => "P",
        egui::Key::Q => "Q",
        egui::Key::R => "R",
        egui::Key::S => "S",
        egui::Key::T => "T",
        egui::Key::U => "U",
        egui::Key::V => "V",
        egui::Key::W => "W",
        egui::Key::X => "X",
        egui::Key::Y => "Y",
        egui::Key::Z => "Z",
        _ => return None,
    };

    let mut name = String::new();
    if ctrl {
        name.push_str("LeftCtrl+");
    }
    if alt {
        name.push_str("LeftAlt+");
    }
    if shift {
        name.push_str("LeftShift+");
    }
    name.push_str(plain);
    Some(name)
}

fn read_arguments() -> (String, PathBuf, SimpleScreen) {
    let mut name = "default".to_string();
    let mut screen = SimpleScreen { width: 1920, height: 1080 };
    let mut args = std::env::args().skip(1);
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--profile" => {
                if let Some(value) = args.next() {
                    name = value;
                }
            }
            "--screen" => {
                if let Some(value) = args.next() {
                    if let Some((width, height)) = parse_screen(&value) {
                        screen = SimpleScreen { width, height };
                    }
                }
            }
            _ => {}
        }
    }
    let dir = dirs::config_dir()
        .unwrap_or_else(|| PathBuf::from("."))
        .join(SIMPLE_DIR);
    let path = dir.join(format!("{}.json", name));
    (name, path, screen)
}

/// Parse a WIDTHxHEIGHT string.
fn parse_screen(text: &str) -> Option<(u32, u32)> {
    let mut parts = text.split('x');
    let width = parts.next()?.trim().parse().ok()?;
    let height = parts.next()?.trim().parse().ok()?;
    Some((width, height))
}

/// Load an existing profile or start a new empty one.
fn load_or_create(name: &str, screen: SimpleScreen) -> SimpleProfile {
    let dir = dirs::config_dir()
        .unwrap_or_else(|| PathBuf::from("."))
        .join(SIMPLE_DIR);
    let path = dir.join(format!("{}.json", name));
    if let Ok(text) = std::fs::read_to_string(&path) {
        if let Ok(profile) = serde_json::from_str::<SimpleProfile>(&text) {
            return profile;
        }
    }
    SimpleProfile {
        name: name.to_string(),
        version: 1,
        screen,
        points: Vec::new(),
    }
}
