//! phantom-droidloom command line interface.
//!
//! Subcommands:
//!
//!   doctor      probe the container and the touch server
//!   quickstart  launch a game and open the editor on it
//!   export      translate a simple profile into an upstream phantom profile
//!   check       audit a simple profile
//!   calibrate   solve the window-offset between the host and the cell

use std::path::PathBuf;

use anyhow::{bail, Context, Result};
use phantom_droidloom_core::config::Config;
use phantom_droidloom_core::container::{container_from_config, ContainerKind};
use phantom_droidloom_core::schema::SimpleProfile;
use serde::Serialize;

mod calibrate;
mod editor_bridge;

const SIMPLE_PROFILE_DIR: &str = "phantom-droidloom/profiles";
const UPSTREAM_PROFILE_DIR: &str = "phantom/profiles";

#[derive(Serialize)]
struct DoctorReport {
    container: String,
    container_running: bool,
    screen: Option<(u32, u32)>,
    android_server: bool,
    android_server_endpoint: String,
    android_server_log: Option<String>,
    problems: Vec<String>,
}

fn main() {
    if let Err(error) = run() {
        eprintln!("error: {:#}", error);
        std::process::exit(1);
    }
}

fn run() -> Result<()> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.is_empty() {
        print_usage();
        return Ok(());
    }

    match args[0].as_str() {
        "doctor" => command_doctor(&args[1..]),
        "quickstart" => command_quickstart(&args[1..]),
        "export" => command_export(&args[1..]),
        "check" => command_check(&args[1..]),
        "calibrate" => calibrate::command(&args[1..]),
        "help" | "--help" | "-h" => {
            print_usage();
            Ok(())
        }
        other => bail!("unknown subcommand: {}", other),
    }
}

fn print_usage() {
    println!(
        "phantom-droidloom - keymap-friendly touch mapping for droidloom\n\
\n\
USAGE:\n\
    phantom-droidloom doctor [--json]\n\
    phantom-droidloom quickstart --package <pkg> [--profile <name>]\n\
    phantom-droidloom export --profile <name> [--out <path>]\n\
    phantom-droidloom check --profile <name> [--json]\n\
    phantom-droidloom calibrate --profile <name> --point <x,y> --screen <wxh>"
    );
}

/// Directory holding the simplified, editor-written profiles.
fn simple_profile_dir() -> PathBuf {
    dirs::config_dir()
        .unwrap_or_else(|| PathBuf::from("."))
        .join(SIMPLE_PROFILE_DIR)
}

/// Directory holding the upstream phantom profiles the daemon loads.
fn upstream_profile_dir() -> PathBuf {
    dirs::config_dir()
        .unwrap_or_else(|| PathBuf::from("."))
        .join(UPSTREAM_PROFILE_DIR)
}

fn load_config() -> Result<Config> {
    Ok(phantom_droidloom_core::config::load_droidloom_config())
}

fn command_doctor(args: &[String]) -> Result<()> {
    let json = args.iter().any(|a| a == "--json");
    let config = load_config()?;
    let container = container_from_config(&config)?;

    let mut problems: Vec<String> = Vec::new();
    let running = container.is_running();
    if !running {
        problems.push(format!("{} container is not running", container.kind().as_str()));
    }

    let screen = if running { container.screen_size().ok() } else { None };

    let mut server_ok = false;
    let mut log = None;
    if running {
        match container.ensure_android_server() {
            Ok(()) => server_ok = true,
            Err(error) => {
                problems.push(format!("touch server unavailable: {:#}", error));
                log = container.android_server_log();
            }
        }
    }

    let endpoint = format!("127.0.0.1:{}", container.server_port());
    let report = DoctorReport {
        container: container.kind().as_str().to_string(),
        container_running: running,
        screen,
        android_server: server_ok,
        android_server_endpoint: endpoint,
        android_server_log: log,
        problems,
    };

    if json {
        println!("{}", serde_json::to_string_pretty(&report)?);
    } else {
        println!("container:      {}", report.container);
        println!("running:        {}", report.container_running);
        match report.screen {
            Some((w, h)) => println!("screen:         {}x{}", w, h),
            None => println!("screen:         unknown"),
        }
        println!("touch server:   {}", report.android_server);
        println!("endpoint:       {}", report.android_server_endpoint);
        for problem in &report.problems {
            println!("problem:        {}", problem);
        }
        if let Some(text) = report.android_server_log {
            println!("--- server log ---");
            println!("{}", text.trim_end());
        }
    }

    if !running || !server_ok {
        std::process::exit(1);
    }
    Ok(())
}

fn command_quickstart(args: &[String]) -> Result<()> {
    let mut package: Option<String> = None;
    let mut profile: Option<String> = None;

    let mut index = 0;
    while index < args.len() {
        match args[index].as_str() {
            "--package" => {
                index += 1;
                package = args.get(index).cloned();
            }
            "--profile" => {
                index += 1;
                profile = args.get(index).cloned();
            }
            other => bail!("unknown argument: {}", other),
        }
        index += 1;
    }

    let package = package.context("quickstart needs --package <package>")?;
    let profile_name = profile.unwrap_or_else(|| package.clone());

    let config = load_config()?;
    let container = container_from_config(&config)?;
    if !container.is_running() {
        bail!("container is not running; start it first");
    }

    match container.kind() {
        ContainerKind::Droidloom => {
            let status = std::process::Command::new("droidloomctl")
                .arg("launch")
                .arg(&package)
                .status()
                .context("cannot run droidloomctl launch")?;
            if !status.success() {
                bail!("droidloomctl launch {} failed", package);
            }
        }
        ContainerKind::Waydroid => {
            let status = std::process::Command::new("waydroid")
                .arg("app")
                .arg("launch")
                .arg(&package)
                .status()
                .context("cannot run waydroid app launch")?;
            if !status.success() {
                bail!("waydroid app launch {} failed", package);
            }
        }
    }

    println!("launched {}", package);
    println!("profile: {}", profile_name);
    editor_bridge::open_editor(&profile_name, container.screen_size().ok())?;
    Ok(())
}

fn command_export(args: &[String]) -> Result<()> {
    let mut profile: Option<String> = None;
    let mut out: Option<PathBuf> = None;

    let mut index = 0;
    while index < args.len() {
        match args[index].as_str() {
            "--profile" => {
                index += 1;
                profile = args.get(index).cloned();
            }
            "--out" => {
                index += 1;
                out = args.get(index).map(PathBuf::from);
            }
            other => bail!("unknown argument: {}", other),
        }
        index += 1;
    }

    let profile = profile.context("export needs --profile <name>")?;
    let simple = load_simple_profile(&profile)?;
    let upstream = phantom_droidloom_core::schema::to_upstream(&simple);
    let json = serde_json::to_string_pretty(&upstream)?;

    let target = match out {
        Some(path) => path,
        None => upstream_profile_dir().join(format!("{}.json", profile)),
    };
    if let Some(parent) = target.parent() {
        std::fs::create_dir_all(parent).ok();
    }
    std::fs::write(&target, format!("{}\n", json))
        .with_context(|| format!("cannot write {}", target.display()))?;

    println!("wrote {}", target.display());
    Ok(())
}

fn command_check(args: &[String]) -> Result<()> {
    let mut profile: Option<String> = None;
    let json = args.iter().any(|a| a == "--json");

    let mut index = 0;
    while index < args.len() {
        if args[index] == "--profile" {
            index += 1;
            profile = args.get(index).cloned();
        }
        index += 1;
    }

    let profile = profile.context("check needs --profile <name>")?;
    let simple = load_simple_profile(&profile)?;
    let report = audit_simple_profile(&simple);

    if json {
        println!("{}", serde_json::to_string_pretty(&report)?);
    } else {
        println!("profile: {}", report.name);
        println!("points: {}", report.points);
        for warning in &report.warnings {
            println!("warning: {}", warning);
        }
        for error in &report.errors {
            println!("error:   {}", error);
        }
    }

    if report.errors.is_empty() {
        Ok(())
    } else {
        std::process::exit(1);
    }
}
/// Load a simplified profile by name from the editor profile directory.
fn load_simple_profile(name: &str) -> Result<SimpleProfile> {
    let path = simple_profile_path(name);
    let text = std::fs::read_to_string(&path)
        .with_context(|| format!("cannot read {}", path.display()))?;
    let profile: SimpleProfile = serde_json::from_str(&text)
        .with_context(|| format!("cannot parse {}", path.display()))?;
    Ok(profile)
}

fn simple_profile_path(name: &str) -> PathBuf {
    simple_profile_dir().join(format!("{}.json", name))
}

#[derive(Serialize)]
pub struct AuditReport {
    pub name: String,
    pub points: usize,
    pub warnings: Vec<String>,
    pub errors: Vec<String>,
}
/// Audit a simplified profile: range, completeness and key conflicts.
pub fn audit_simple_profile(profile: &SimpleProfile) -> AuditReport {
    let mut warnings: Vec<String> = Vec::new();
    let mut errors: Vec<String> = Vec::new();
    let mut seen: Vec<(String, String)> = Vec::new();

    for point in &profile.points {
        if !(0.0..=1.0).contains(&point.x) || !(0.0..=1.0).contains(&point.y) {
            errors.push(format!(
                "point {} is outside the screen (x={}, y={})",
                point.id, point.x, point.y
            ));
        }
        if point.r <= 0.0 {
            errors.push(format!("point {} has a non-positive radius", point.id));
        }
        if point.is_incomplete() {
            errors.push(format!("point {} is missing a binding", point.id));
        }

        let mut keys: Vec<(String, String)> = Vec::new();
        if let Some(key) = &point.key {
            keys.push(("key".to_string(), key.clone()));
        }
        if let Some(directions) = &point.keys {
            let pairs = [
                ("up", &directions.up),
                ("down", &directions.down),
                ("left", &directions.left),
                ("right", &directions.right),
            ];
            for (name, value) in pairs {
                if let Some(value) = value {
                    keys.push((name.to_string(), value.clone()));
                }
            }
        }

        for (slot, key) in keys {
            match seen.iter().find(|(_, existing)| existing == &key) {
                Some((_, owner)) => errors.push(format!(
                    "key {} is bound to both {} and {} ({})",
                    key, owner, point.id, slot
                )),
                None => seen.push((point.id.clone(), key.clone())),
            }
        }
    }

    if profile.points.is_empty() {
        warnings.push("profile has no points yet".to_string());
    }

    AuditReport {
        name: profile.name.clone(),
        points: profile.points.len(),
        warnings,
        errors,
    }
}
