//! Container abstraction: the Android side of a touch mapper.
//!
//! Phantom upstream hard-codes Waydroid. This crate keeps the same injection
//! protocol (app_process + InputManager.injectInputEvent) but talks to the
//! container through a small trait so droidloom can drive it over adb.

use std::path::Path;
use std::process::Output;

use crate::error::{PhantomError, Result};

#[derive(Debug, Clone, Copy, PartialEq, Eq, serde::Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ContainerKind {
    Waydroid,
    Droidloom,
}

impl ContainerKind {
    pub fn as_str(self) -> &'static str {
        match self {
            ContainerKind::Waydroid => "waydroid",
            ContainerKind::Droidloom => "droidloom",
        }
    }
}

/// Everything the mapper needs from an Android container.
pub trait Container: Send + Sync {
    fn kind(&self) -> ContainerKind;

    /// Run a command inside the container and return its output.
    fn exec(&self, command: &[&str]) -> Result<Output>;

    /// Copy a host file into the container.
    fn push(&self, local: &Path, remote: &str) -> Result<()>;

    /// Host address the in-container touch server is reachable at.
    fn server_host(&self) -> Result<String>;

    /// Port the in-container touch server listens on.
    fn server_port(&self) -> u16;

    /// Make sure the touch server jar runs inside the container.
    fn ensure_android_server(&self) -> Result<()>;

    /// Container-side log tail of the touch server, when readable.
    fn android_server_log(&self) -> Option<String>;

    /// Whether the container is currently usable.
    fn is_running(&self) -> bool;

    /// Make sure the host can reach the container touch server.
    ///
    /// For droidloom this is the adb forward tunnel; for Waydroid the
    /// container IP is directly routable and nothing has to be done.
    fn ensure_forward(&self) -> Result<()> {
        Ok(())
    }

    /// The Android display size, in pixels.
    fn screen_size(&self) -> Result<(u32, u32)>;
}

pub fn command_error(program: &str, output: &Output) -> PhantomError {
    let stderr = String::from_utf8_lossy(&output.stderr);
    let stdout = String::from_utf8_lossy(&output.stdout);
    PhantomError::TouchBackend(format!(
        "{} failed ({}): {}{}",
        program,
        output.status,
        stderr.trim(),
        if stdout.trim().is_empty() {
            String::new()
        } else {
            format!("\n{}", stdout.trim())
        }
    ))
}

pub mod droidloom;
pub mod factory;

pub use factory::{container_from_config, resolve_kind};
pub mod waydroid;

#[cfg(test)]
mod tests;
