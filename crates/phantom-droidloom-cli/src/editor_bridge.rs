//! Bridge between the CLI and the overlay editor.
//!
//! The editor is a separate binary so the CLI stays usable on a headless box.
//! This module finds it, hands over the profile and the screen size, and
//! falls back to a clear message when it is not installed.

use std::path::PathBuf;

use anyhow::{bail, Result};

/// Locate the editor binary.
pub fn editor_binary() -> Option<PathBuf> {
    let mut candidates: Vec<PathBuf> = Vec::new();
    if let Ok(path) = std::env::var("PATH") {
        for dir in std::env::split_paths(&path) {
            candidates.push(dir.join("phantom-droidloom-editor"));
        }
    }
    if let Ok(home) = std::env::var("HOME") {
        candidates.push(PathBuf::from(&home).join(".local/bin/phantom-droidloom-editor"));
    }
    candidates.into_iter().find(|path| path.is_file())
}

/// Open the editor on a profile, passing the container screen size.
pub fn open_editor(profile: &str, screen: Option<(u32, u32)>) -> Result<()> {
    let binary = match editor_binary() {
        Some(path) => path,
        None => bail!(
            "the overlay editor is not installed; build phantom-droidloom-editor or put it on PATH"
        ),
    };

    let mut command = std::process::Command::new(&binary);
    command.arg("--profile").arg(profile);
    if let Some((width, height)) = screen {
        command.arg("--screen").arg(format!("{}x{}", width, height));
    }
    let status = command
        .status()
        .map_err(|e| anyhow::anyhow!("cannot start {}: {}", binary.display(), e))?;
    if !status.success() {
        bail!("the editor exited with {}", status);
    }
    Ok(())
}
