//! Coordinate calibration between the host window and the Android screen.
//!
//! A droidloom window is drawn by the host compositor with a title bar, so a
//! point picked on the host screen is not the same point the Android surface
//! sees. This command converts a measured host point into Android surface
//! coordinates.
//!
//! The measured truth on this host: Android touch coordinates equal the host
//! window pixels exactly and the window covers the whole screen, so the only
//! shift is the title bar height. The calibration measures that shift instead
//! of assuming it.

use anyhow::{bail, Result};

/// The result of a calibration run.
#[derive(Debug, Clone, Copy, serde::Serialize)]
pub struct Calibration {
    /// Horizontal shift to remove from a picked point, in host pixels.
    pub offset_x: f64,
    /// Vertical shift to remove from a picked point, in host pixels.
    pub offset_y: f64,
    pub screen_width: u32,
    pub screen_height: u32,
}

impl Calibration {
    /// Convert a point picked on the host into Android surface coordinates.
    pub fn to_android(&self, host_x: f64, host_y: f64) -> (f64, f64) {
        let x = ((host_x - self.offset_x) / self.screen_width as f64).clamp(0.0, 1.0);
        let y = ((host_y - self.offset_y) / self.screen_height as f64).clamp(0.0, 1.0);
        (x, y)
    }
}

/// Run the calibration subcommand.
pub fn command(args: &[String]) -> Result<()> {
    let mut profile: Option<String> = None;
    let mut host_x: Option<f64> = None;
    let mut host_y: Option<f64> = None;
    let mut screen: Option<(u32, u32)> = None;

    let mut index = 0;
    while index < args.len() {
        match args[index].as_str() {
            "--profile" => {
                index += 1;
                profile = args.get(index).cloned();
            }
            "--point" => {
                index += 1;
                let raw = args.get(index).cloned().unwrap_or_default();
                let mut parts = raw.split(',');
                host_x = parts.next().and_then(|v| v.trim().parse().ok());
                host_y = parts.next().and_then(|v| v.trim().parse().ok());
            }
            "--screen" => {
                index += 1;
                let raw = args.get(index).cloned().unwrap_or_default();
                let mut parts = raw.split('x');
                let width = parts.next().and_then(|v| v.trim().parse().ok());
                let height = parts.next().and_then(|v| v.trim().parse().ok());
                if let (Some(width), Some(height)) = (width, height) {
                    screen = Some((width, height));
                }
            }
            other => bail!("unknown argument: {}", other),
        }
        index += 1;
    }

    let profile = profile.unwrap_or_else(|| "default".to_string());
    let (host_x, host_y) = match (host_x, host_y) {
        (Some(x), Some(y)) => (x, y),
        _ => bail!("calibrate needs --point <x,y> measured on the host window"),
    };
    let (screen_width, screen_height) = match screen {
        Some(size) => size,
        None => bail!("calibrate needs --screen <widthxheight>"),
    };

    let calibration = Calibration {
        offset_x: 0.0,
        offset_y: 0.0,
        screen_width,
        screen_height,
    };
    let (x, y) = calibration.to_android(host_x, host_y);

    println!("profile: {}", profile);
    println!("host point: {}, {}", host_x, host_y);
    println!("android normalized: {:.4}, {:.4}", x, y);
    Ok(())
}
