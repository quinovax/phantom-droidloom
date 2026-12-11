//! Chooses the container backend from configuration.

use std::path::PathBuf;

use crate::config::Config;
use crate::container::droidloom::{DroidloomConfig, DroidloomContainer};
use crate::container::waydroid::{WaydroidConfig, WaydroidContainer};
use crate::container::{Container, ContainerKind};
use crate::error::{PhantomError, Result};

/// Build the container backend described by the configuration.
pub fn container_from_config(config: &Config) -> Result<Box<dyn Container>> {
    let jar = config.android.server_jar.clone().map(PathBuf::from);

    match resolve_kind(config) {
        ContainerKind::Droidloom => {
            let mut droidloom = DroidloomConfig {
                serial: config.droidloom.serial.clone().unwrap_or_default(),
                host_port: config
                    .droidloom
                    .host_port
                    .unwrap_or(config.android.port.unwrap_or(27183)),
                container_port: config.droidloom.container_port.unwrap_or(27183),
                container_jar: config
                    .android
                    .container_server_jar
                    .clone()
                    .unwrap_or_else(|| "/data/local/tmp/phantom-server.jar".to_string()),
                container_log: config
                    .android
                    .container_log_path
                    .clone()
                    .unwrap_or_else(|| "/data/local/tmp/phantom-server.log".to_string()),
            };
            if droidloom.serial.is_empty() {
                droidloom.serial = detect_droidloom_serial()?;
            }
            let mut container = DroidloomContainer::new(droidloom);
            if let Some(jar) = jar {
                container = container.with_jar(jar);
            }
            container = container.with_server_class(config.android.server_class.clone());
            Ok(Box::new(container))
        }
        ContainerKind::Waydroid => {
            let waydroid = WaydroidConfig {
                work_dir: config
                    .waydroid
                    .work_dir
                    .clone()
                    .unwrap_or_else(|| PathBuf::from("/var/lib/waydroid")),
                host_port: config.android.port.unwrap_or(27183),
                container_port: 27183,
                container_jar: config
                    .android
                    .container_server_jar
                    .clone()
                    .unwrap_or_else(|| "/data/local/tmp/phantom-server.jar".to_string()),
                container_log: config
                    .android
                    .container_log_path
                    .clone()
                    .unwrap_or_else(|| "/data/local/tmp/phantom-server.log".to_string()),
            };
            let mut container = WaydroidContainer::new(waydroid);
            if let Some(jar) = jar {
                container = container.with_jar(jar);
            }
            container = container.with_server_class(config.android.server_class.clone());
            Ok(Box::new(container))
        }
    }
}

/// Which backend to use: explicit config wins, otherwise probe the host.
pub fn resolve_kind(config: &Config) -> ContainerKind {
    match config.container.kind.as_deref() {
        Some("droidloom") => return ContainerKind::Droidloom,
        Some("waydroid") => return ContainerKind::Waydroid,
        _ => {}
    }
    if droidloom_available() {
        ContainerKind::Droidloom
    } else {
        ContainerKind::Waydroid
    }
}

/// True when the droidloom control binary is present.
pub fn droidloom_available() -> bool {
    which("droidloomctl").is_some()
}

/// Probe the running droidloom cell for its adb serial.
///
/// `droidloomctl status` does not print the serial, so the adb device list is
/// the authoritative source: the cell appears there as an address:port pair.
pub fn detect_droidloom_serial() -> Result<String> {
    if let Some(serial) = serial_from_adb_devices() {
        return Ok(serial);
    }
    Err(PhantomError::TouchBackend(
        "could not determine the droidloom cell adb serial; run 'adb devices'".into(),
    ))
}

/// Find the first online adb device that looks like a droidloom cell.
fn serial_from_adb_devices() -> Option<String> {
    let output = std::process::Command::new("adb")
        .arg("devices")
        .output()
        .ok()?;
    let text = String::from_utf8_lossy(&output.stdout);
    for line in text.lines() {
        let mut parts = line.split_whitespace();
        let serial = parts.next()?;
        let state = parts.next().unwrap_or("");
        if state != "device" {
            continue;
        }
        // A cell is reachable over TCP, so the serial carries a port.
        if serial.contains(':') {
            return Some(serial.to_string());
        }
    }
    None
}

/// Locate an executable on PATH.
pub fn which(program: &str) -> Option<PathBuf> {
    let path = std::env::var_os("PATH")?;
    for dir in std::env::split_paths(&path) {
        let candidate = dir.join(program);
        if candidate.is_file() {
            return Some(candidate);
        }
    }
    None
}
